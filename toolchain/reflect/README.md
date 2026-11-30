# OrionReflect

Offline executable analysis, AOB signature scanning, x64 instruction operand extraction, and reflection cache validation for **No Man's Sky (Steam / Windows x64)**.

## Usage

```bash
python -m orion_reflect.reflect
```

Generates and validates `re_knowledge/orion_reflect_cache.json`, including:
- PE timestamp, image size, and `.text` section FNV-1a 64-bit hash.
- 1-hit unique RVAs for all OrionCore native hooks and helpers.
- Dynamically derived struct offsets for `cGcPlayerEnvironment`, `cGcPlayerState`, and `cGcPlayerShipOwnership`.
## On-Demand New Symbol Discovery (`OrionDiscover`)

Runs **only** when invoked manually by a developer (never at game runtime). Works 100% standalone on `NMS.exe` using the PE `.pdata` table:

```bash
# 1. Find a string in NMS.exe
python -m orion_reflect.discover strings "PORTALPAGE"

# 2. Find functions referencing that string (exact begin/end via .pdata)
python -m orion_reflect.discover xrefs "UI/PORTAL/PORTALPAGE.MBIN"

# 3. Inspect direct callers (and auto-detect gApplication + struct offset)
python -m orion_reflect.discover callers 0x2C7980

# 4. Generate a verified 1-hit unique AOB ready for OrionReflect.AOB_SIGNATURES
python -m orion_reflect.discover propose MyNewSymbol 0x2C7980
```
