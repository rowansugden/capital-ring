"""
The Capital Ring and the parks along it: printable stage maps, and an interactive map to explore.

- `routes`: fetching a named OSM walking route and its stages, and which features it passes.
- `greens`: London's green spaces, water and boroughs — the project's own snapshot, and reading it.
- `walk`: the ring against the parks, stage by stage, as tables.
- `maps`: the printable maps (matplotlib, in the house style).
- `site`: the interactive map, built as a static site; `web/` holds its page and script.
- `overpass`: the Overpass client the route fetching goes through.
- `cli/`: the commands — `import-green-spaces`, `render-maps`, `build-site`, `serve-site`.
"""
