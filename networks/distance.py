from distance_2points import distance_xy_deg

# x = longitude, y = latitude (from your file)
x1, y1 = 126.82544724604978, 37.20123505766674
x2, y2 =  126.826819, 37.19999

d = distance_xy_deg(x1, y1, x2, y2)
print("Distance (m):", d)

