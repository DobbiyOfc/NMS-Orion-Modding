# WebDocApi Data Provenance

The files under `docs/WebDocApi/data/` are **generated documentation schemas and metadata catalogs** produced from:

1. **Orion SDK API definitions**: `sdk/luau/types/orion.v1.d.luau`, `api/api-schema.json`, and `toolchain/scripts/validate_api_schema.py`.
2. **Community-documented No Man's Sky MBIN/EXML structural schemas** (field names and types only — no copyrighted game textures, audio, meshes, or proprietary binary assets from `PCBANKS` are redistributed).

Before publishing a public release, verify that no raw game assets from `GAMEDATA/PCBANKS` are included in `docs/WebDocApi/data/`.
