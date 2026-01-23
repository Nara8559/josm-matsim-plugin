"""
Demand stream scaling using Poisson augmentation.

This module implements methodologically sound demand scaling for DRT simulation:
1. Poisson augmentation: Each request generates Poisson(λ) copies
2. Temporal jittering: Copies are spread within ±jitter_seconds of original time
3. Spatial perturbation: Optional Gaussian noise on coordinates

Theoretical foundation:
- Lewis, P.A.W., & Shedler, G.S. (1979). "Simulation of nonhomogeneous Poisson 
  processes by thinning." Naval Research Logistics Quarterly.
- Cinlar, E. (1972). "Superposition and decomposition of point processes."
  Journal of Applied Probability.

Usage:
    scaler = DemandScaler(scale_factor=2.5, seed=42)
    scaled_df = scaler.scale_stream(original_df)
    scaler.export(scaled_df, "output_path.csv")
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Tuple, List
import warnings

import numpy as np
import pandas as pd


@dataclass
class ScalingConfig:
    """Configuration for demand scaling."""
    
    # Scale factor (λ for Poisson distribution)
    scale_factor: float = 2.0
    
    # Temporal jittering: uniform random offset within ±jitter_seconds
    jitter_seconds: float = 30.0
    
    # Spatial perturbation: Gaussian noise on coordinates
    spatial_perturbation: bool = True
    spatial_noise_meters: float = 50.0  # Standard deviation in meters
    
    # Random seed for reproducibility
    seed: int = 42
    
    # Validation thresholds
    max_hourly_mape: float = 0.15  # Max 15% hourly distribution error
    
    def __post_init__(self):
        if self.scale_factor <= 0:
            raise ValueError(f"scale_factor must be positive, got {self.scale_factor}")
        if self.jitter_seconds < 0:
            raise ValueError(f"jitter_seconds must be non-negative, got {self.jitter_seconds}")
        if self.spatial_noise_meters < 0:
            raise ValueError(f"spatial_noise_meters must be non-negative, got {self.spatial_noise_meters}")


@dataclass
class ScalingValidation:
    """Validation results for scaled demand stream."""
    
    original_count: int = 0
    scaled_count: int = 0
    expected_count: float = 0.0
    actual_scale_ratio: float = 0.0
    
    # Hourly distribution metrics
    hourly_mape: float = 0.0
    max_hourly_error: float = 0.0
    
    # Temporal metrics
    time_ordering_preserved: bool = True
    min_inter_arrival_seconds: float = 0.0
    
    # Spatial metrics (if perturbation applied)
    mean_spatial_displacement_m: float = 0.0
    max_spatial_displacement_m: float = 0.0
    
    # Validation status
    passed: bool = True
    warnings: List[str] = field(default_factory=list)
    
    def summary(self) -> Dict:
        """Return summary as dictionary."""
        return {
            "original_count": self.original_count,
            "scaled_count": self.scaled_count,
            "expected_count": self.expected_count,
            "actual_scale_ratio": round(self.actual_scale_ratio, 3),
            "hourly_mape": round(self.hourly_mape, 4),
            "max_hourly_error": round(self.max_hourly_error, 4),
            "time_ordering_preserved": self.time_ordering_preserved,
            "min_inter_arrival_seconds": round(self.min_inter_arrival_seconds, 2),
            "mean_spatial_displacement_m": round(self.mean_spatial_displacement_m, 2),
            "passed": self.passed,
            "warnings": self.warnings,
        }


class DemandScaler:
    """
    Scale demand streams using Poisson augmentation with temporal jittering.
    
    This class implements a methodologically sound approach to demand scaling:
    
    1. **Poisson Augmentation**: For scale factor λ, each original request
       generates N copies where N ~ Poisson(λ). This preserves the Poisson
       process properties of arrival streams.
    
    2. **Temporal Jittering**: Copies are spread within ±jitter_seconds of
       the original timestamp using uniform random perturbation. This prevents
       unrealistic temporal bunching.
    
    3. **Spatial Perturbation** (optional): Gaussian noise added to coordinates
       to prevent identical O-D pairs. Default: σ = 50 meters.
    
    References:
        Lewis & Shedler (1979), Cinlar (1972)
    
    Example:
        >>> scaler = DemandScaler(scale_factor=2.5)
        >>> scaled_df = scaler.scale_stream(original_df)
        >>> print(scaler.validation.summary())
    """
    
    # Approximate meters per degree at Hwaseong latitude (~37.2°N)
    # 1 degree latitude ≈ 111,000 meters
    # 1 degree longitude ≈ 111,000 * cos(37.2°) ≈ 88,500 meters
    METERS_PER_DEG_LAT = 111000.0
    METERS_PER_DEG_LON = 88500.0
    
    def __init__(
        self,
        scale_factor: float = 2.0,
        jitter_seconds: float = 30.0,
        spatial_perturbation: bool = True,
        spatial_noise_meters: float = 50.0,
        seed: int = 42
    ):
        """
        Initialize demand scaler.
        
        Parameters
        ----------
        scale_factor : float
            Scaling multiplier (λ for Poisson distribution). 
            2.0 = ~200% of original, 3.0 = ~300%, etc.
        jitter_seconds : float
            Maximum temporal jitter in seconds (±jitter_seconds).
            Default: 30 seconds.
        spatial_perturbation : bool
            Whether to add Gaussian noise to coordinates.
            Default: True.
        spatial_noise_meters : float
            Standard deviation of spatial noise in meters.
            Default: 50 meters.
        seed : int
            Random seed for reproducibility.
        """
        self.config = ScalingConfig(
            scale_factor=scale_factor,
            jitter_seconds=jitter_seconds,
            spatial_perturbation=spatial_perturbation,
            spatial_noise_meters=spatial_noise_meters,
            seed=seed
        )
        self.rng = np.random.RandomState(seed)
        self.validation: Optional[ScalingValidation] = None
    
    def scale_stream(
        self,
        df: pd.DataFrame,
        preserve_zones: bool = True
    ) -> pd.DataFrame:
        """
        Scale a demand stream using Poisson augmentation.
        
        Parameters
        ----------
        df : pd.DataFrame
            Original demand stream with columns:
            - time: Request timestamp
            - o_x, o_y: Origin coordinates (lon, lat)
            - d_x, d_y: Destination coordinates (lon, lat)
            - o, d: Origin/destination zone IDs
            - hour: Hour of day
            - (other columns preserved)
        preserve_zones : bool
            If True, spatial perturbation won't change zone assignments.
            Currently not enforced (would require zone shapefile lookup).
        
        Returns
        -------
        pd.DataFrame
            Scaled demand stream, sorted by time.
        """
        # Validate input
        required_cols = ['time', 'o_x', 'o_y', 'd_x', 'd_y', 'o', 'd', 'hour']
        missing = [col for col in required_cols if col not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")
        
        # Reset RNG for reproducibility
        self.rng = np.random.RandomState(self.config.seed)
        
        # Store original for validation
        original_df = df.copy()
        original_df['time'] = pd.to_datetime(original_df['time'])
        
        # Generate scaled rows
        scaled_rows = []
        spatial_displacements = []
        
        for idx, row in original_df.iterrows():
            # Number of copies from Poisson distribution
            n_copies = self.rng.poisson(self.config.scale_factor)
            
            # Generate copies
            for i in range(n_copies):
                new_row = row.copy()
                
                # Temporal jittering: uniform within ±jitter_seconds
                if self.config.jitter_seconds > 0:
                    jitter_sec = self.rng.uniform(
                        -self.config.jitter_seconds,
                        self.config.jitter_seconds
                    )
                    new_row['time'] = row['time'] + pd.Timedelta(seconds=jitter_sec)
                
                # Spatial perturbation: Gaussian noise
                if self.config.spatial_perturbation and self.config.spatial_noise_meters > 0:
                    # Convert meters to degrees
                    noise_lat = self.rng.normal(0, self.config.spatial_noise_meters / self.METERS_PER_DEG_LAT)
                    noise_lon = self.rng.normal(0, self.config.spatial_noise_meters / self.METERS_PER_DEG_LON)
                    
                    # Perturb origin
                    new_row['o_y'] = row['o_y'] + noise_lat
                    new_row['o_x'] = row['o_x'] + noise_lon
                    
                    # Perturb destination (independent noise)
                    noise_lat_d = self.rng.normal(0, self.config.spatial_noise_meters / self.METERS_PER_DEG_LAT)
                    noise_lon_d = self.rng.normal(0, self.config.spatial_noise_meters / self.METERS_PER_DEG_LON)
                    new_row['d_y'] = row['d_y'] + noise_lat_d
                    new_row['d_x'] = row['d_x'] + noise_lon_d
                    
                    # Track displacement for validation
                    displacement_o = np.sqrt(
                        (noise_lat * self.METERS_PER_DEG_LAT)**2 +
                        (noise_lon * self.METERS_PER_DEG_LON)**2
                    )
                    displacement_d = np.sqrt(
                        (noise_lat_d * self.METERS_PER_DEG_LAT)**2 +
                        (noise_lon_d * self.METERS_PER_DEG_LON)**2
                    )
                    spatial_displacements.extend([displacement_o, displacement_d])
                
                # Assign new unique index
                new_row['idx'] = len(scaled_rows)
                scaled_rows.append(new_row)
        
        # Create scaled DataFrame
        if len(scaled_rows) == 0:
            # Edge case: Poisson gave 0 for all rows (very unlikely but possible)
            warnings.warn("Scaled stream is empty! Try increasing scale_factor or using different seed.")
            scaled_df = original_df.iloc[:0].copy()
        else:
            scaled_df = pd.DataFrame(scaled_rows)
        
        # Sort by time
        scaled_df = scaled_df.sort_values('time').reset_index(drop=True)
        
        # Update idx to match new order
        scaled_df['idx'] = range(len(scaled_df))
        
        # Validate scaling
        self.validation = self._validate_scaling(original_df, scaled_df, spatial_displacements)
        
        return scaled_df
    
    def _validate_scaling(
        self,
        original: pd.DataFrame,
        scaled: pd.DataFrame,
        spatial_displacements: List[float]
    ) -> ScalingValidation:
        """
        Validate the scaled stream against expected properties.
        
        Checks:
        1. Total count approximately matches expected (Poisson variance)
        2. Hourly distribution preserved (MAPE check)
        3. Time ordering is valid
        4. Spatial displacements are reasonable
        """
        validation = ScalingValidation()
        validation.original_count = len(original)
        validation.scaled_count = len(scaled)
        validation.expected_count = len(original) * self.config.scale_factor
        
        if validation.original_count > 0:
            validation.actual_scale_ratio = validation.scaled_count / validation.original_count
        else:
            validation.actual_scale_ratio = 0.0
        
        # Check total count (allow Poisson variance)
        # Poisson std = sqrt(λ * n), so relative std = 1/sqrt(λ * n)
        expected_std = np.sqrt(validation.expected_count)
        count_diff = abs(validation.scaled_count - validation.expected_count)
        if count_diff > 3 * expected_std:  # 3-sigma check
            validation.warnings.append(
                f"Scaled count {validation.scaled_count} differs significantly from expected "
                f"{validation.expected_count:.0f} (>{3*expected_std:.0f} = 3σ)"
            )
        
        # Hourly distribution check
        if len(scaled) > 0 and 'hour' in original.columns:
            original_hourly = original.groupby('hour').size()
            scaled_hourly = scaled.groupby('hour').size()
            
            # Expected hourly = original * scale_factor
            expected_hourly = original_hourly * self.config.scale_factor
            
            # Compute MAPE for common hours
            common_hours = sorted(set(original_hourly.index) & set(scaled_hourly.index))
            if len(common_hours) > 0:
                ape_values = []
                for hour in common_hours:
                    expected = expected_hourly.get(hour, 0)
                    actual = scaled_hourly.get(hour, 0)
                    if expected > 0:
                        ape = abs(actual - expected) / expected
                        ape_values.append(ape)
                
                if ape_values:
                    validation.hourly_mape = np.mean(ape_values)
                    validation.max_hourly_error = max(ape_values)
                    
                    if validation.hourly_mape > self.config.max_hourly_mape:
                        validation.warnings.append(
                            f"Hourly MAPE {validation.hourly_mape:.2%} exceeds threshold "
                            f"{self.config.max_hourly_mape:.2%}"
                        )
        
        # Time ordering check
        if len(scaled) > 1:
            times = pd.to_datetime(scaled['time'])
            validation.time_ordering_preserved = times.is_monotonic_increasing
            
            # Minimum inter-arrival time
            time_diffs = times.diff().dropna().dt.total_seconds()
            if len(time_diffs) > 0:
                validation.min_inter_arrival_seconds = time_diffs.min()
        
        # Spatial displacement check
        if spatial_displacements:
            validation.mean_spatial_displacement_m = np.mean(spatial_displacements)
            validation.max_spatial_displacement_m = max(spatial_displacements)
            
            # Warn if max displacement is unreasonably large (>500m)
            if validation.max_spatial_displacement_m > 500:
                validation.warnings.append(
                    f"Max spatial displacement {validation.max_spatial_displacement_m:.0f}m > 500m threshold"
                )
        
        # Overall pass/fail
        validation.passed = (
            validation.hourly_mape <= self.config.max_hourly_mape and
            validation.time_ordering_preserved and
            len(validation.warnings) == 0
        )
        
        return validation
    
    def export(
        self,
        df: pd.DataFrame,
        output_path: str,
        include_metadata: bool = True
    ) -> Path:
        """
        Export scaled demand stream to CSV.
        
        Parameters
        ----------
        df : pd.DataFrame
            Scaled demand stream
        output_path : str
            Output file path
        include_metadata : bool
            If True, also write a companion .json metadata file
        
        Returns
        -------
        Path
            Path to output CSV file
        """
        output_path = Path(output_path)
        
        # Ensure time is formatted consistently
        df_export = df.copy()
        df_export['time'] = pd.to_datetime(df_export['time']).dt.strftime('%Y-%m-%d %H:%M:%S')
        
        # Export CSV
        df_export.to_csv(output_path, index=False)
        print(f"✅ Exported scaled stream: {len(df)} requests → {output_path}")
        
        # Export metadata
        if include_metadata and self.validation is not None:
            import json
            metadata = {
                "scaling_config": {
                    "scale_factor": self.config.scale_factor,
                    "jitter_seconds": self.config.jitter_seconds,
                    "spatial_perturbation": self.config.spatial_perturbation,
                    "spatial_noise_meters": self.config.spatial_noise_meters,
                    "seed": self.config.seed,
                },
                "validation": self.validation.summary(),
                "methodology": {
                    "method": "Poisson augmentation with temporal jittering",
                    "references": [
                        "Lewis & Shedler (1979). Simulation of nonhomogeneous Poisson processes by thinning.",
                        "Cinlar (1972). Superposition and decomposition of point processes.",
                    ],
                    "description": (
                        f"Each original request generates N ~ Poisson({self.config.scale_factor}) copies. "
                        f"Copies are temporally jittered within ±{self.config.jitter_seconds}s. "
                        + (f"Spatial coordinates perturbed with Gaussian noise (σ={self.config.spatial_noise_meters}m)."
                           if self.config.spatial_perturbation else "No spatial perturbation applied.")
                    ),
                },
            }
            
            metadata_path = output_path.with_suffix('.json')
            with open(metadata_path, 'w') as f:
                json.dump(metadata, f, indent=2)
            print(f"   Metadata: {metadata_path}")
        
        return output_path
    
    def print_summary(self):
        """Print scaling summary to console."""
        if self.validation is None:
            print("No scaling performed yet. Call scale_stream() first.")
            return
        
        v = self.validation
        print("\n" + "="*60)
        print("DEMAND SCALING SUMMARY")
        print("="*60)
        print(f"Scale Factor:        {self.config.scale_factor}x")
        print(f"Original Requests:   {v.original_count}")
        print(f"Scaled Requests:     {v.scaled_count}")
        print(f"Expected Requests:   {v.expected_count:.0f}")
        print(f"Actual Scale Ratio:  {v.actual_scale_ratio:.3f}x")
        print("-"*60)
        print(f"Hourly MAPE:         {v.hourly_mape:.2%}")
        print(f"Max Hourly Error:    {v.max_hourly_error:.2%}")
        print(f"Time Order Valid:    {v.time_ordering_preserved}")
        print(f"Min Inter-arrival:   {v.min_inter_arrival_seconds:.1f}s")
        if self.config.spatial_perturbation:
            print(f"Mean Displacement:   {v.mean_spatial_displacement_m:.1f}m")
            print(f"Max Displacement:    {v.max_spatial_displacement_m:.1f}m")
        print("-"*60)
        status = "✅ PASSED" if v.passed else "⚠️  WARNINGS"
        print(f"Validation Status:   {status}")
        if v.warnings:
            print("Warnings:")
            for w in v.warnings:
                print(f"  - {w}")
        print("="*60 + "\n")


def scale_demand_stream(
    input_path: str,
    output_path: str,
    scale_factor: float = 2.0,
    jitter_seconds: float = 30.0,
    spatial_perturbation: bool = True,
    spatial_noise_meters: float = 50.0,
    seed: int = 42
) -> Tuple[pd.DataFrame, ScalingValidation]:
    """
    Convenience function to scale a demand stream file.
    
    Parameters
    ----------
    input_path : str
        Path to input CSV file
    output_path : str
        Path for output CSV file
    scale_factor : float
        Scaling multiplier (2.0 = 200%, 3.0 = 300%, etc.)
    jitter_seconds : float
        Temporal jitter range in seconds
    spatial_perturbation : bool
        Whether to add spatial noise
    spatial_noise_meters : float
        Standard deviation of spatial noise
    seed : int
        Random seed
    
    Returns
    -------
    scaled_df : pd.DataFrame
        Scaled demand stream
    validation : ScalingValidation
        Validation results
    """
    # Load input
    df = pd.read_csv(input_path)
    print(f"📂 Loaded: {input_path} ({len(df)} requests)")
    
    # Create scaler
    scaler = DemandScaler(
        scale_factor=scale_factor,
        jitter_seconds=jitter_seconds,
        spatial_perturbation=spatial_perturbation,
        spatial_noise_meters=spatial_noise_meters,
        seed=seed
    )
    
    # Scale
    scaled_df = scaler.scale_stream(df)
    
    # Print summary
    scaler.print_summary()
    
    # Export
    scaler.export(scaled_df, output_path)
    
    return scaled_df, scaler.validation

