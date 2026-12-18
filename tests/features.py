from blendless import *
# textures
brick = tex.material(tex.bricks(), uv_scale=1/0.6)
wall = box(3, 2, 0.25).drop(0).mat(brick).named("wall")
floor = box(6, 0.1, 4).drop(-0.1).mat(tex.material(tex.paving(), uv_scale=0.5)).named("floor")
col = cylinder(0.25, 2.5, 32).drop(0).move(2, 0, 1).uv_cylinder().mat(tex.material(tex.marble(), roughness=0.3)).named("column")
flag = plane(1.5, 1).rotate(90, 0, 0).uv_planar('z').mat(Material("flag", "#ffffff", texture=tex.stripes(('#cc0000', '#ffffff', '#006600'), (2, 3, 2)), double_sided=True)).move(-1.5, 2.6, 0.5).named("flag")
pole = cylinder(0.03, 3.2).drop(0).move(-2.27, 0, 0.5).mat(MAT.steel).named("pole")
fan = Group(*[box(0.6, 0.02, 0.12).move(0.35, 0, 0).rotate(0, a, 0) for a in (0, 120, 240)], name="fan").mat(MAT.gold).move(0, 2.3, 1.2)
fan = fan.animate(2, rotate=(0, 360, 0), pivot=(0, 2.3, 1.2)).named("fan")
ball = sphere(0.2).move(2, 2.95, 1).mat('red').animate(1, move=(0, 0.4, 0), loop='pingpong').named("ball")
model = Group(floor, wall, col, flag, pole, fan, ball, name="features")
