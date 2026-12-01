# NMS Orion Documentation

NMS Orion is organized into **3 independent layers** so you can build mods using **NMS Orion Studio**, or work **100% from VS Code + PowerShell** using only the SDK, runtime, and APIs:

| Guide Area | Who It Is For | Guides Included |
|---|---|---|
| **[SDK/](SDK/README.md)** | Modders & CLI users (no Studio needed) | [Overview](SDK/README.md) · [First Mod Tutorial](SDK/first-mod-tutorial.md) · [Setup & CLI Reference](SDK/setup-and-cli.md) · [Publishing for Nexus Mods](SDK/nexus-publishing.md) |
| **[MODULES/](MODULES/README.md)** & **[THREAT_MODEL](THREAT_MODEL.md)** | Advanced modders & contributors | [Overview](MODULES/README.md) · [Native Runtime & Luau VM](MODULES/native-runtime.md) · [Threat Model & Sandbox](THREAT_MODEL.md) · [Data Deltas, UI & Shaders](MODULES/data-ui-and-shaders.md) · [3D Models, Bones & PBR](MODULES/3d-models-and-animations.md) |
| **[APIs/](APIs/README.md)** | Luau mod authors (`@orion/v1`) | [API Overview & VS Code / WebDocApi](APIs/README.md) · [Player, Environment & World](APIs/player-and-world.md) · [Audio, UI & Shaders](APIs/audio-ui-and-shaders.md) · [Globals, Events & Storage](APIs/globals-events-and-storage.md) · [Advanced: `orion.unsafe` & Native Extensions](APIs/unsafe-and-native-extensions.md) |
| **[STUDIO/](STUDIO/README.md)** | Desktop IDE & visual tool users | [Studio Overview](STUDIO/README.md) · [Luau IDE & Settings](STUDIO/luau-ide-and-settings.md) · [PCBANKS Asset Browser & Previews](STUDIO/asset-browser-and-previews.md) · [3D Converter, Shader Lab & Delta Editor](STUDIO/converters-and-editors.md) · [Community Plugin SDK](STUDIO/community-plugin-sdk.md) |

## Quick Start
- **Want to build your first mod in 5 minutes?** Start with the [First Mod Tutorial](SDK/first-mod-tutorial.md).
- **Prefer VS Code + Terminal?** Check [Setup & CLI Reference](SDK/setup-and-cli.md) and [Luau LSP Setup](APIs/README.md).
- **Prefer a visual desktop IDE?** Open `studio\dist\OrionStudio.exe` and read [Orion Studio Overview](STUDIO/README.md).

## Quick Links
- **Web API Reference**: [docs/WebDocApi/index.html](WebDocApi/index.html) (`docs\WebDocApi\docs_site.bat`)
- **Luau LSP Types**: [sdk/luau/types/orion.v1.d.luau](../sdk/luau/types/orion.v1.d.luau)
- **Third-Party Licenses**: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)
