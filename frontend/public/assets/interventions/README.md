# ClimateVerse intervention assets

These low-poly GLB assets are procedural placeholders generated from Three.js geometry because Blender is unavailable.

- `solar-array.glb`: 2 x 2 photovoltaic array with frames, cell dividers, supports, and mounting brackets.
- `tree-sapling.glb`, `tree-young.glb`, `tree-medium.glb`, `tree-mature.glb`: branch and canopy variations for progressive tree growth.
- `electric-bus.glb`: modern city bus body, windows, doors, headlights, and wheels.
- `ev-charging-station.glb`: charging unit, display, cable, connector, base, and status light.

The assets are loaded once through Drei's cached `useGLTF` and instanced by `InterventionAssetLoader.tsx`. The model generator is `frontend/scripts/create_intervention_assets.mjs`. Re-run it after changing procedural geometry:

```text
cd frontend
node scripts/create_intervention_assets.mjs
```

The files contain no external textures. Geometry is intentionally low-poly for the current laptop target. Replace these GLBs with authored Blender assets later without changing the integration API.
