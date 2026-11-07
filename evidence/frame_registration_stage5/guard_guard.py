import cadquery as cq
outer_length=88.60000000008787; outer_width=48.60000000006843; inner_length=80.60000000008787; inner_width=40.60000000006843
height=8.0; center_x=0.0; center_y=0.0; base_z=0.0
hole_diameter=2.0; points=[(-42.30000000004394, -22.300000000034213), (-42.30000000004394, 22.300000000034213), (42.30000000004394, -22.300000000034213), (42.30000000004394, 22.300000000034213)]
model=cq.Workplane('XY').rect(outer_length,outer_width).rect(inner_length,inner_width).extrude(height).translate((center_x,center_y,base_z))
holes=cq.Workplane('XY').pushPoints(points).circle(hole_diameter/2).extrude(height+2).translate((0,0,base_z-1))
model=model.cut(holes)
