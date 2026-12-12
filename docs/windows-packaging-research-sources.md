# Windows packaging, Python runtime and VC++ prerequisite research (#140 tasks 2–4) — sources

[Parent record and current limitations](windows-packaging-research.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

## Sources

The listed public pages were requested/read 2026-12-10 UTC. The two listed licence DOCX files were downloaded for text-only reading; no executable or installer URL was fetched. Page observations are snapshots; where stated above, behavior or applicability remains UNVERIFIED.

| URL | Page/request date (UTC) | Used for |
| --- | --- | --- |
| [PyInstaller PyPI JSON](https://pypi.org/pypi/pyinstaller/json) | 2026-12-10 | Version, dates, classifiers, license |
| [PyInstaller changelog](https://pyinstaller.org/en/stable/CHANGES.html) | 2026-12-10 | Python 3.14 support, bootloader notes |
| [PyInstaller license](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/COPYING.txt) | 2026-12-10 | GPL and bootloader exception; component licenses |
| [PyInstaller usage](https://pyinstaller.org/en/stable/usage.html) | 2026-12-10 | Onedir default, collection and signing documentation |
| [PyInstaller feature notes](https://pyinstaller.org/en/stable/feature-notes.html) | 2026-12-10 | Signing integration scope |
| [PyInstaller operating mode](https://pyinstaller.org/en/stable/operating-mode.html) | 2026-12-10 | Antivirus/code-signing page-text search |
| [PyInstaller when things go wrong](https://pyinstaller.org/en/stable/when-things-go-wrong.html) | 2026-12-10 | Antivirus/code-signing page-text search |
| [PyInstaller common issues](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html) | 2026-12-10 | Antivirus/code-signing page-text search |
| [PyInstaller advanced topics](https://pyinstaller.org/en/stable/advanced-topics.html) | 2026-12-10 | Reproducible-build controls |
| [PyInstaller hooks documentation](https://pyinstaller.org/en/stable/hooks.html) | 2026-12-10 | `collect_delvewheel_libs_directory` helper |
| [`hook-numpy.py`](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/hooks/hook-numpy.py) | 2026-12-10 | NumPy hook: dynamic libraries and delvewheel note |
| [PyInstaller bindepend source](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/depend/bindepend.py) | 2026-12-10 | Relative binary destination behavior |
| [PyInstaller dylib source](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/depend/dylib.py) | 2026-12-10 | Default DLL exclusion/re-inclusion lists and basename matching |
| [hooks-contrib tree](https://github.com/pyinstaller/pyinstaller-hooks-contrib/tree/master/_pyinstaller_hooks_contrib/stdhooks) | 2026-12-10 | onnxruntime hook observation |
| [Nuitka PyPI JSON](https://pypi.org/pypi/nuitka/json) | 2026-12-10 | Version and license |
| [Nuitka README](https://github.com/Nuitka/Nuitka/blob/main/README.rst) | 2026-12-10 | Python/compiler/DLL/output facts |
| [Nuitka license](https://raw.githubusercontent.com/Nuitka/Nuitka/main/LICENSE.txt) | 2026-12-10 | AGPL terms |
| [Nuitka runtime exception](https://raw.githubusercontent.com/Nuitka/Nuitka/main/LICENSE-RUNTIME.txt) | 2026-12-10 | Runtime exception scope |
| [Nuitka commercial edition](https://nuitka.net/doc/commercial.html) | 2026-12-10 | Commercial edition existence |
| [cx_Freeze PyPI JSON](https://pypi.org/pypi/cx-freeze/json) | 2026-12-10 | Version, classifiers, license |
| [cx_Freeze changelog](https://raw.githubusercontent.com/marcelotduarte/cx_Freeze/main/CHANGELOG.md) | 2026-12-10 | Python 3.14 support, `bdist_msi` support on 3.13/3.14, `freeze-core` package split, release history |
| [cx_Freeze setup script docs](https://cx-freeze.readthedocs.io/en/stable/setup_script.html) | 2026-12-10 | `bdist_msi` and other built-in installer commands; `include-msvcr` options |
| [cx_Freeze license](https://raw.githubusercontent.com/marcelotduarte/cx_Freeze/main/LICENSE.md) | 2026-12-10 | License terms |
| [cx_Freeze FAQ](https://cx-freeze.readthedocs.io/en/stable/faq.html) | 2026-12-10 | VC++ runtime handling |
| [Briefcase PyPI JSON](https://pypi.org/pypi/briefcase/json) | 2026-12-10 | Version and license |
| [Briefcase Windows app docs](https://briefcase.readthedocs.io/en/stable/reference/platforms/windows/app.html) | 2026-12-10 | Windows output, MSI, signing options (`--file-digest`, `--timestamp-url`, `--use-local-machine-stores`) |
| [Briefcase Windows signing docs](https://briefcase.readthedocs.io/en/stable/how-to/code-signing/windows.html) | 2026-12-10 | Certificate store signing capability |
| [Inno Setup download](https://jrsoftware.org/isdl.php) | 2026-12-10 | Recommended version and release date |
| [Inno Setup license](https://jrsoftware.org/files/is/license.txt) | 2026-12-10 | License and notice conditions |
| [Inno Setup order page](https://jrsoftware.org/isorder.php) | 2026-12-10 | Commercial-user license request |
| [Inno privileges docs](https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm) | 2026-12-10 | Elevation modes |
| [Inno download function](https://jrsoftware.org/ishelp/topic_isxfunc_downloadtemporaryfile.htm) | 2026-12-10 | HTTPS and optional SHA-256 |
| [Inno SignTool docs](https://jrsoftware.org/ishelp/topic_setup_signtool.htm) | 2026-12-10 | Signing capabilities |
| [Inno ShellExec docs](https://jrsoftware.org/ishelp/topic_isxfunc_shellexec.htm) | 2026-12-10 | Execution credentials and ShellExec verbs |
| [Inno script DLL docs](https://jrsoftware.org/ishelp/topic_scriptdll.htm) | 2026-12-10 | Importing Windows API functions with `external` |
| [WinVerifyTrust API](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust) | 2026-12-10 | Trust validation; signer identity must be checked separately |
| [Inno Setup 6.5 whats-new](https://jrsoftware.org/files/is6.5-whatsnew.htm) | 2026-12-10 | ISSig is separate from Authenticode |
| [Inno GetVersionNumbers docs](https://jrsoftware.org/ishelp/topic_isxfunc_getversionnumbers.htm) | 2026-12-10 | `GetVersionNumbers` reads file version numbers |
| [Inno RegQueryDWordValue docs](https://jrsoftware.org/ishelp/topic_isxfunc_regquerydwordvalue.htm) | 2026-12-10 | `RegQueryDWordValue` takes a root key |
| [Inno Setup 6 whats-new](https://jrsoftware.org/files/is6-whatsnew.htm) | 2026-12-10 | TLS 1.3, `notimestamp`, and commercial-license feature history |
| [Inno Setup 7 whats-new](https://jrsoftware.org/files/is7-whatsnew.htm) | 2026-12-10 | Signing Setup, uninstaller and temporary copies |
| [NSIS download](https://nsis.sourceforge.io/Download) | 2026-12-10 | Release date |
| [NSIS releases](https://sourceforge.net/projects/nsis/files/NSIS%203/) | 2026-12-10 | Release history |
| [NSIS license](https://nsis.sourceforge.io/License) | 2026-12-10 | Core and compression-module licenses |
| [NSIS Chapter 4 docs](https://nsis.sourceforge.io/Docs/Chapter4.html) | 2026-12-10 | `RequestExecutionLevel` choices and default |
| [NSIS Chapter 5 docs](https://nsis.sourceforge.io/Docs/Chapter5.html) | 2026-12-10 | `!finalize` and `!uninstfinalize` hooks |
| [NScurl plugin](https://nsis.sourceforge.io/NScurl_plug-in) | 2026-12-10 | Transport capabilities and listed plugin licenses |
| [inetc plugin](https://nsis.sourceforge.io/Inetc_plug-in) | 2026-12-10 | WinInet download transport |
| [WiX releases API](https://api.github.com/repos/wixtoolset/wix/releases) | 2026-12-10 | Release and MSI asset |
| [WiX repository](https://github.com/wixtoolset/wix) | 2026-12-10 | License, fee notice, build requirements |
| [WiX OSMFEULA](https://raw.githubusercontent.com/wixtoolset/wix/main/OSMFEULA.txt) | 2026-12-10 | Fee threshold and terms |
| [WiX Burn ExePackage docs](https://docs.firegiant.com/wix/schema/wxs/exepackage/) | 2026-12-10 | `DetectCondition`, `DownloadUrl`, `PerMachine`, `Permanent`, exit-code elements |
| [WiX Burn ExePackagePayload docs](https://docs.firegiant.com/wix/schema/wxs/exepackagepayload/) | 2026-12-10 | Required remote payload fields/hash and certificate properties |
| [GitHub Actions Windows 2025 runner image README](https://raw.githubusercontent.com/actions/runner-images/main/images/windows/Windows2025-Readme.md) | 2026-12-10 | Preinstalled Inno Setup, WiX, cached Python 3.14.10 listing and absent NSIS listing |
| [python.org Windows downloads](https://www.python.org/downloads/windows/) | 2026-12-10 | Current CPython patches and Windows files |
| [Python 3.14.10 release](https://www.python.org/downloads/release/python-31410/) | 2026-12-10 | Superseded status, hashes, Sigstore, SBOM, eMudhra intermediate CA statement |
| [Python Windows usage docs](https://docs.python.org/3.14/using/windows.html) | 2026-12-10 | Embeddable, manager, NuGet, alternatives; Windows 10+ support (section 4.5); full installer marked deprecated (section 4.11 heading) |
| [CPython 3.14 layout source](https://raw.githubusercontent.com/python/cpython/3.14/PC/layout/main.py) | 2026-12-10 | Runtime DLL layout and LICENSE.txt |
| [CPython 3.14 pyproject.props](https://raw.githubusercontent.com/python/cpython/3.14/PCbuild/pyproject.props) | 2026-12-10 | Runtime DLL discovery source |
| [python-build-standalone README](https://github.com/astral-sh/python-build-standalone) | 2026-12-10 | Maintainer and distributions |
| [python-build-standalone releases API](https://api.github.com/repos/astral-sh/python-build-standalone/releases) | 2026-12-10 | 3.14.11 release assets |
| [PBS running docs](https://gregoryszorc.com/docs/python-build-standalone/main/running.html) | 2026-12-10 | Platform and license metadata; licensing notes (`libedit` instead of readline; `_gdbm` disabled; GPL-3 components noted) |
| [PBS distributions docs](https://gregoryszorc.com/docs/python-build-standalone/main/distributions.html) | 2026-12-10 | CRT feature metadata |
| [Microsoft latest supported VC Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) | 2026-12-10 | Architecture, version and permalinks; Visual Studio 2015 end of support (2025-10-15) |
| [Microsoft latest supported VC Redistributable page](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) | 2026-12-10 | Permalinks, no hashes, v14 version not listed; updated 2026-08-04 |
| [Microsoft x64 VC Redistributable permalink](https://aka.ms/vc14/vc_redist.x64.exe) | 2026-12-10 | Documented as the floating x64 permalink on the Microsoft latest-supported page; the URL itself was not fetched |
| [Microsoft redistributing Visual C++ files](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) | 2026-12-10 | Prerequisite guidance, registry, command line, redistribution terms |
| [Windows Installer error codes](https://learn.microsoft.com/en-us/windows/win32/msi/error-codes) | 2026-12-10 | 1638, 1641, 3010 meanings |
| [Microsoft VC Redistributable troubleshooting](https://learn.microsoft.com/en-us/cpp/windows/troubleshoot-vc-redistributable-installation-issues?view=msvc-170) | 2026-12-10 | Reported failure codes |
| [Microsoft VC Redist license redirect](https://aka.ms/VCRedistLicense) | 2026-12-10 | Redirect destination; license document re-read 2026-12-10; text is silent on install-time downloads |
| [VC++ v14 Redistributable and Runtime licence](https://visualstudio.microsoft.com/wp-content/uploads/2026/07/Visual-C-V14-License-Redistributable_and_Runtime_ENU-2-1.docx) | 2026-12-10 | Licence text, last updated 2025-10-01 |
| [Visual Studio 2026 Community licence](https://visualstudio.microsoft.com/wp-content/uploads/2026/07/Visual_Studio_2026-License-Community_ENU-2-1.docx) | 2026-12-10 | Community usage, distributable code and build devices terms |
| [Visual Studio Redistribution page](https://aka.ms/VisualStudioRedistTxt) (resolves to https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution) | 2026-12-10 | Distributable List, VC runtime files, unmodified files under `VC\\redist`, download-page limitation |
| [Visual Studio Community page](https://visualstudio.microsoft.com/vs/community/) | 2026-12-10 | Community usage summary (individuals; organization limits) |
| [`microsoft/winget-pkgs` VC++ manifest directory](https://github.com/microsoft/winget-pkgs/tree/master/manifests/m/Microsoft/VCRedist/2015%2B/x64) | 2026-12-10 | Community manifest: versioned URL, SHA-256, success code 3010, `elevatesSelf`, version list |
| [Winget VC++ 14.52.37029.0 manifest (raw)](https://raw.githubusercontent.com/microsoft/winget-pkgs/master/manifests/m/Microsoft/VCRedist/2015%2B/x64/14.52.37029.0/Microsoft.VCRedist.2015+.x64.installer.yaml) | 2026-12-10 | Manifest details and community-tool header |
| [VC++ 14.52.37029.0 x64 installer URL](https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe) | Listed in manifest read 2026-12-10; URL not fetched | Versioned URL as listed in community Winget manifest; no binary downloaded |
| [NumPy pyproject](https://raw.githubusercontent.com/numpy/numpy/main/pyproject.toml) | 2026-12-10 | Windows wheel repair command |
| [NumPy repair script](https://raw.githubusercontent.com/numpy/numpy/main/tools/wheels/repair_windows.sh) | 2026-12-10 | Delvewheel invocation |
| [delvewheel README](https://github.com/adang1345/delvewheel) | 2026-12-10 | DLL vendoring, mangling, signature note |
| [Repository development guide](development.md#local-python-bootstrap) | Repository observation | Python patch pin and managed interpreter workflow |
| [Repository source-validity evidence](source-validity.md#dependency-license-and-packaging-evidence) | Repository observation | Prior minimal blake3 smoke build |
| [Repository speech runtime evidence](speech-runtime-provenance-evidence.md) | Repository observation | Locked bundle, DLL facts, U10/U12 and notice evidence |
| [Repository licensing policy](licensing.md#release-time-verification) | Repository observation | Exact-artifact review requirements |
