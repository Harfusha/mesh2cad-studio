import cadquery as cq
outer_radius=14.999999999995637; bore_radius=5.999999999990863; height=16.0
model=cq.Workplane('XY').circle(outer_radius).circle(bore_radius).extrude(height)
