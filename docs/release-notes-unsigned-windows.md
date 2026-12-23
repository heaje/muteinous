# Release-note wording for unsigned Windows releases

For the maintainer. Paste the block below into the GitHub draft release notes of a release that includes an unsigned Windows installer, before publishing it. No installer exists yet, and the release workflow does not add this text.

Before publishing:

- Replace both `<...>` placeholders. The Smart App Control test on Windows 11, covering the installer and the bundled binaries, is required by the [2026-12-10 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141).
- Check the [privacy statement](privacy.md) and [code signing policy](code-signing-policy.md) against what the release actually contains.
- Confirm the installer is attached to the release and listed in `SHA256SUMS`; the current release workflow covers only the wheel, sdist and build metadata.

```markdown
## Code signing policy

**This release is not code signed**, so Windows cannot show a verified publisher for it.
[Code signing policy](https://github.com/heaje/muteinous/blob/main/docs/code-signing-policy.md) · [Privacy statement](https://github.com/heaje/muteinous/blob/main/docs/privacy.md)

### Check your download

Download only from this GitHub Releases page. In PowerShell, run
`Get-FileHash -Algorithm SHA256 .\<installer file name>`
and compare the result with `SHA256SUMS` on this page. A match shows you have the file published here; it does not replace a signature.

### SmartScreen

Windows may show "Windows protected your PC". If you downloaded the file from this page and the checksum matches, select **More info**, then **Run anyway**. New unsigned versions start without reputation, so you may see this again after updating. A work or school PC may not let you continue.

### Smart App Control (Windows 11)

If Smart App Control is on, it may block the installer or a file the application loads. There is no "Run anyway" for this, and Microsoft provides no way to allow a single app. Turning Smart App Control off removes its protection for all software; that is your decision, not a step we recommend.

Result of testing this release with Smart App Control on: <what was tested and what was blocked>
```
