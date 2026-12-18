"""Game location: the Independence Stele (State Emblem of Tajikistan) in central Dushanbe + the real
surroundings within 300 m from OpenStreetMap: fountain alley to the Ismoil Somoni monument (east),
parks, paths, roads, buildings (Palace of Nations area) and trees.

Origin = the stele (38.573931 N, 68.780091 E). +X = east, -Z = north. Units: meters.
Map data (c) OpenStreetMap contributors, ODbL - credit it in the game.
"""
import runpy, os
from blendless import *

LAT, LON = 38.573931, 68.780091
here = os.path.dirname(os.path.abspath(__file__))
stele = runpy.run_path(os.path.join(here, 'stele_dushanbe.py'), run_name='lib')['model']
stele = stele.rotate(0, 90, 0).move(0, 0.08, 0)        # stairs face east, toward the fountain alley
city = geo.city(LAT, LON, radius=300, exclude=[(0, 0, 36)], park_trees=0.003)
model = Group(city, stele, name='dushanbe_stele_location')

if __name__ == '__main__':
    show(model)
