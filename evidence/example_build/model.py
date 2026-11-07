import cadquery as cq
length=80.0; width=40.0; thickness=5.0
hole_diameter=5.000000000009979; pitch_x=59.99999999999987; pitch_y=20.000000000000338
points=[(x,y) for x in (-pitch_x/2,pitch_x/2) for y in (-pitch_y/2,pitch_y/2)]
model=cq.Workplane('XY').box(length,width,thickness,centered=(True,True,False))
model=model.faces('>Z').workplane().pushPoints(points).hole(hole_diameter)
