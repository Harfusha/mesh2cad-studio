import cadquery as cq
length=80.00000000008788; width=40.000000000068425; thickness=5.0
hole_diameter=5.000000000004624; pitch_x=59.99999999998957; pitch_y=19.999999999992905
points=[(x,y) for x in (-pitch_x/2,pitch_x/2) for y in (-pitch_y/2,pitch_y/2)]
model=cq.Workplane('XY').box(length,width,thickness,centered=(True,True,False))
model=model.faces('>Z').workplane().pushPoints(points).hole(hole_diameter)
