# Code signing policy

**Muteinous is not code signed.** No release is signed, no Windows installer has been released yet, and Muteinous has not applied to, or been accepted by, any code signing program.

The project source remains Apache-2.0. The installed application includes GPL components through PyAV, and the combined application is under GPL v3; the applicable release obligations remain open in the [licensing inventory](licensing-inventory.md).

## Releases today

- The first Windows release, including a stable release, may ship unsigned. It will be labeled as unsigned.
- Official releases are published on [GitHub Releases](https://github.com/heaje/muteinous/releases) with a `SHA256SUMS` file. To check a download, run `Get-FileHash -Algorithm SHA256 <file>` in PowerShell and compare the result with the entry in that file. A match shows you have the file published there. It does not identify a publisher or replace a signature.

## Windows warnings for unsigned files

**SmartScreen** may show "Windows protected your PC" when you run a downloaded unsigned file. Each new unsigned version starts without reputation. If you trust the download and its checksum matches, choose **Run anyway** (you may need to select **More info** first). Organization policy can block this completely. See [Microsoft's SmartScreen description](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation).

**Smart App Control** (Windows 11) checks software with Microsoft's cloud service. If the service cannot make a confident prediction and the file has no valid signature, the file is blocked. This applies to all executable files, not only downloaded ones, so it can also affect a component an application loads. Microsoft provides [no way to allow a single app](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions), and a matching checksum does not change the result. Whether Smart App Control blocks Muteinous has not been tested, because no installer exists yet. It must be tested before the first Windows release is published.

## Planned signing route

The intended later route is [SignPath Foundation](https://signpath.org), which signs open-source software. If it is used, Windows would show "SignPath Foundation" as the publisher. An application would be made only after an unsigned installer release exists, and acceptance is SignPath's decision. If SignPath declines, releases stay unsigned; no paid signing service is planned.

If signing is adopted:

- Only files built from this project's source would be signed. Third-party libraries would be left as their authors published them, signed or not.
- Signed files would be built from this repository by GitHub Actions, and each release would need manual approval before signing.
- This page will be updated, including the attribution SignPath requires.

## Team and roles

The project currently has one maintainer, [@heaje](https://github.com/heaje), the repository owner. SignPath's conditions name three roles: authors, reviewers and approvers of signing requests. If one person may hold all three, that would be the maintainer. Whether SignPath accepts a one-person team is not yet known.

## Privacy

Muteinous's [privacy statement](privacy.md) describes what is sent over a network (model downloads you approve) and how Muteinous turns off the Windows telemetry in Microsoft's ONNX Runtime. It links the privacy policies of the services and components involved.

## Reporting a problem

To report a suspicious file or a violation of this policy, [open an issue](https://github.com/heaje/muteinous/issues).
