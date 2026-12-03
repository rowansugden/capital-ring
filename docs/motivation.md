# Motivation

## What this is

A guide to the Capital Ring — London's 126 km, fifteen-stage signposted walk — told through the
parks it passes. An interactive map for exploring it, stage by stage or whole, and a set of
printable stage maps for carrying on the walk.

## Why the Capital Ring

The Capital Ring is a circular walk round inner London, through its suburbs, roughly 125 km long
and officially divided into 15 stages. I first heard of the route from a friend in the autumn of 2026. He was
walking it with a friend of his: at weekends they would travel in from opposite sides of London,
meet, and carry on where they had left off. I decided to walk it myself, ticking off the stages
with whoever wanted to join me for each leg.

London is a city I don't know well, and I have always been curious to get to know it better. So one
weekend, at a loose end with nothing planned, I took the train in and began the first stage at
Woolwich on a brilliant, crisp autumn morning. On that first leg you quickly realise how much green
space there is in London, and how varied the landscape is, giving you impressive views of both the
central London skyline and the surrounding countryside.

This map is a little side project of mine: a way to explore the route and get a quick feel for it
as a whole. The route is built so much around London's parks and green spaces that I thought it
would be a nice way to see it, through the lens of that green space. (The same words are on the
interactive map, under "About this map".)

## Where it came from

Urban_Green_Spaces maps and measures green space in UK towns and cities
from OpenStreetMap. Walking stage 1 of the Capital Ring raised the question "which parks does this
walk actually go through?", and the answer grew there: first a list, then a map of the whole ring,
then one map per stage with every park named. The route code and the stage maps were the most
finished thing in that project, and the least like the rest of it — a route has no boundary, so it
fits none of the per-place machinery — so they moved here to become a project of their own.

Two things from Urban_Green_Spaces were wanted together:

- **The styling app's look**: the faded Positron street map under the green, the serif sidebar
  full of figures, everything about a place a click away.
- **The printable stage maps' content**: the route in crimson, the parks it goes through in deep
  green, every name on the page.

The interactive map is the two combined.

## Constraints shaping the approach

- **OpenStreetMap is the only source.** Where the route goes is an OSM relation, and what counts as
  a park is whatever is tagged `leisure=park`, `natural=wood` and so on (`greens.PARKS_TAGS`). The
  map is only as good as the tagging, and the figures move when it changes.
- **Overpass is shared and rate-limited.** The green spaces for 33 boroughs took Urban_Green_Spaces
  an overnight batch runner to download reliably; this project reuses those downloads through a
  one-off snapshot rather than repeating that machinery. Only the route itself is fetched here.
- **The interactive map should be publishable as it stands** — static files, no server code — so it
  can go on any static host when it is ready to share.
