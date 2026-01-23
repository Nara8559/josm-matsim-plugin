#!/usr/bin/env python3
"""
Scale demand streams using Poisson augmentation.

This script scales real-time demand CSV files by a configurable factor using
methodologically sound Poisson augmentation with temporal jittering.

Methodology:
    For scale factor λ, each original request generates N ~ Poisson(λ) copies.
    Copies are temporally jittered (±30s) and optionally spatially perturbed (±50m).
    
    References:
    - Lewis & Shedler (1979). Simulation of nonhomogeneous Poisson processes by thinning.
    - Cinlar (1972). Superposition and decomposition of point processes.

Usage:
    # Scale base scenario by 2.5x
    python scripts/data_prep/scale_demand.py --scale 2.5 --scenario base
    
    # Scale all scenarios by 3.0x with custom output directory
    python scripts/data_prep/scale_demand.py --scale 3.0 --all --output-dir outputs/scaled_demand
    
    # Scale without spatial perturbation
    python scripts/data_prep/scale_demand.py --scale 2.0 --scenario base --no-spatial

Output:
    Creates scaled CSV files with naming convention:
    {scenario}_real_time_{scale}x.csv  (e.g., base_real_time_2.5x.csv)
    
    Also creates companion .json metadata files with scaling parameters.
"""

import argparse
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from demand_scaling import DemandScaler, scale_demand_stream


def main():
    parser = argparse.ArgumentParser(
        description="Scale demand streams using Poisson augmentation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    # Required arguments
    parser.add_argument(
        "--scale", "-s",
        type=float,
        required=True,
        help="Scale factor (e.g., 2.0 for 200%%, 2.5 for 250%%, 3.0 for 300%%)"
    )
    
    # Scenario selection
    scenario_group = parser.add_mutually_exclusive_group(required=True)
    scenario_group.add_argument(
        "--scenario",
        choices=["base", "S1", "S2", "S3", "S4"],
        help="Single scenario to scale"
    )
    scenario_group.add_argument(
        "--all",
        action="store_true",
        help="Scale all scenarios (base, S1, S2, S3, S4)"
    )
    
    # Optional arguments
    parser.add_argument(
        "--output-dir", "-o",
        type=str,
        default=None,
        help="Output directory (default: same as input)"
    )
    parser.add_argument(
        "--jitter",
        type=float,
        default=30.0,
        help="Temporal jitter range in seconds (default: 30)"
    )
    parser.add_argument(
        "--no-spatial",
        action="store_true",
        help="Disable spatial perturbation"
    )
    parser.add_argument(
        "--spatial-noise",
        type=float,
        default=50.0,
        help="Spatial noise standard deviation in meters (default: 50)"
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed (default: 42)"
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Input data directory (default: data/demands/hwaseong/real_time)"
    )
    
    args = parser.parse_args()
    
    # Validate scale factor
    if args.scale <= 0:
        parser.error("Scale factor must be positive")
    if args.scale < 0.1:
        parser.error("Scale factor < 0.1 not supported (use reweighting.py for thinning)")
    
    # Set up paths
    if args.data_dir:
        data_dir = Path(args.data_dir)
    else:
        data_dir = PROJECT_ROOT / "data" / "demands" / "hwaseong" / "real_time"
    
    if args.output_dir:
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        output_dir = data_dir
    
    # Determine scenarios to process
    if args.all:
        scenarios = ["base", "S1", "S2", "S3", "S4"]
    else:
        scenarios = [args.scenario]
    
    # Process each scenario
    print("\n" + "="*70)
    print(f"DEMAND SCALING: {args.scale}x")
    print(f"Scenarios: {', '.join(scenarios)}")
    print(f"Temporal jitter: ±{args.jitter}s")
    print(f"Spatial perturbation: {'OFF' if args.no_spatial else f'ON (σ={args.spatial_noise}m)'}")
    print(f"Seed: {args.seed}")
    print("="*70 + "\n")
    
    results = []
    
    for scenario in scenarios:
        # Input file
        input_file = data_dir / f"{scenario}_real_time.csv"
        if not input_file.exists():
            print(f"⚠️  Input file not found: {input_file}")
            continue
        
        # Output file with scale in name
        scale_str = f"{args.scale:.1f}".replace(".", "_")
        output_file = output_dir / f"{scenario}_real_time_{args.scale}x.csv"
        
        print(f"\n📊 Processing: {scenario}")
        print(f"   Input:  {input_file}")
        print(f"   Output: {output_file}")
        
        try:
            scaled_df, validation = scale_demand_stream(
                input_path=str(input_file),
                output_path=str(output_file),
                scale_factor=args.scale,
                jitter_seconds=args.jitter,
                spatial_perturbation=not args.no_spatial,
                spatial_noise_meters=args.spatial_noise,
                seed=args.seed
            )
            
            results.append({
                "scenario": scenario,
                "input_count": validation.original_count,
                "output_count": validation.scaled_count,
                "actual_ratio": validation.actual_scale_ratio,
                "hourly_mape": validation.hourly_mape,
                "passed": validation.passed
            })
            
        except Exception as e:
            print(f"❌ Error processing {scenario}: {e}")
            import traceback
            traceback.print_exc()
    
    # Summary
    if results:
        print("\n" + "="*70)
        print("SCALING SUMMARY")
        print("="*70)
        print(f"{'Scenario':<10} {'Input':>8} {'Output':>8} {'Ratio':>8} {'MAPE':>8} {'Status':>10}")
        print("-"*70)
        
        total_input = 0
        total_output = 0
        
        for r in results:
            status = "✅ OK" if r["passed"] else "⚠️  WARN"
            print(f"{r['scenario']:<10} {r['input_count']:>8} {r['output_count']:>8} "
                  f"{r['actual_ratio']:>7.2f}x {r['hourly_mape']:>7.1%} {status:>10}")
            total_input += r["input_count"]
            total_output += r["output_count"]
        
        print("-"*70)
        print(f"{'TOTAL':<10} {total_input:>8} {total_output:>8} "
              f"{total_output/total_input:>7.2f}x")
        print("="*70)
        print(f"\n✅ Scaled {len(results)} scenario(s) by {args.scale}x")
        print(f"   Files written to: {output_dir}\n")


if __name__ == "__main__":
    main()

