from blendless import *

# Y is up, meters, +Z = front. Every op returns a new object, chain freely.
wood = Material("wood", "#9a6535", roughness=0.8)

top = box(1.2, 0.05, 0.7, bevel=0.01).drop(0.72).mat(wood)
legs = Group(*[box(0.06, 0.72, 0.06).drop(0).move(x, 0, z).mat(wood)
               for x in (-0.55, 0.55) for z in (-0.3, 0.3)])

model = Group(top, legs, name="table")

if __name__ == "__main__":
    show(model)
