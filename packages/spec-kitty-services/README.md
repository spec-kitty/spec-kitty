# spec-kitty-services

The optional companion of [`spec-kitty-cli`](https://pypi.org/project/spec-kitty-cli/). It carries the pinned, digest-verified
native service builds the CLI pins for one platform, where the service's owner ships one, so an install works offline
from the first use:

```bash
pip install "spec-kitty-cli[services]"
```

- **Version-locked.** Its version always equals the `spec-kitty-cli` version. A companion built for another CLI version
  offers nothing, and the CLI fetches its own pinned build on first use instead.
- **Digest-checked.** The CLI runs a bundled binary only when its bytes match the sha256 the CLI itself pins.
- **Platforms.** linux x86_64 and aarch64 (glibc 2.39 or newer), macOS on Apple Silicon, Windows x64. Every other host
  gets a binary-free wheel, and the CLI fetches on first use as it does without the companion.
- **Native builds are optional.** A service's owner decides per platform whether to ship a native build. Where the pinned
  release has none for the host, the companion carries nothing for that service, and the CLI fetches the pinned jar on
  first use and runs it on a Java 25 runtime. The charter service is proposed to ship as a jar only.
- **Never carried:** the events read service, which stays off user machines.

Built from the pinned `service-v*` release assets, never rebuilt. See ADR 2026-10-29-1, Amendments 2026-10-31 and
2026-12-18, in the spec-kitty repository.
