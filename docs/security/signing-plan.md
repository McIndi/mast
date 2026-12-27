# Signing plan (draft)

Status: draft for Grant. Nothing here is signed, published or switched on. Prices and limits were read on 2026-12-27. Each one links to the page it came from. "Unchecked" means that I could not confirm it on a vendor page.

## What exists today

`release.yml` runs on a version tag. For each release it:

- builds the installers (4 platforms, 4 bundles each) and the GHCR images,
- makes a GitHub artifact attestation of the build (SLSA provenance) for each installer and each image,
- makes a second attestation that links each installer to its own SBOM,
- attaches the SBOM of each installer, the SBOM of the wheel, the pip-audit report and a `SHA256SUMS` file to the release.

MAST is not published to PyPI by `release.yml`. The repository `McIndi/mast` is public, and the McIndi organization is on the GitHub Free plan (read with the API on 2026-12-27). Release files have signed GitHub artifact attestations (Sigstore). The installers, the images and the Windows executables carry no code signature of their own: no Authenticode signature, and no cosign or key signature.

## Options

### PyPI trusted publishing and attestations

- Trusted publishing replaces a long-lived API token with an OpenID Connect token. The token lives 15 minutes. Source: [PyPI, Trusted Publishers](https://docs.pypi.org/trusted-publishers/).
- PyPI attestations follow PEP 740. A file can have up to two (SLSA provenance and a PyPI publish attestation). GitHub Actions, GitLab CI/CD and Google Cloud can sign them. Source: [PyPI, Attestations](https://docs.pypi.org/attestations/).
- Cost: neither page names a fee. Whether a private repository can publish this way: the pages do not say. Unchecked. The repository is public, so it does not matter now.
- It only applies when MAST goes to PyPI. Decision for Grant: publish the wheel to PyPI or not.

### Sigstore and cosign keyless

- Keyless signing binds a short-lived certificate to an OIDC identity (Fulcio). Each signing event goes to a public transparency log (Rekor). Source: [Sigstore, Cosign signing overview](https://docs.sigstore.dev/cosign/signing/overview/).
- Sigstore calls its public service free to use for all developers: [Sigstore, About](https://docs.sigstore.dev/about/overview/). No usage limit or uptime promise appears on the three Sigstore pages that I read. Unchecked.
- The log is public. The Sigstore pages do not say how this applies to a private repository. For a private repository, see the next section: GitHub uses its own instance.
- For MAST it adds little: GitHub attestations on a public repository already use the Sigstore public instance (next section).

### GitHub artifact attestations

- An attestation is a signed claim about the workflow, repository, commit and trigger. It gives SLSA v1.0 Build Level 2 by itself. Public repositories use the Sigstore public good instance, and the record goes to a public log. Private repositories use GitHub's own Sigstore instance, which has no transparency log and works only with GitHub Actions. Source: [GitHub Docs, Artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations).
- Plan limit: public repositories on all current plans. Private or internal repositories need GitHub Enterprise Cloud. Not supported on GitHub Enterprise Server. Source: [actions/attest README](https://github.com/actions/attest). The GitHub Docs pages above state no plan limit, so this one rests on the README only.
- Consequence for MAST: free today, because the repository is public. If it goes private, attestations stop on the Free plan. The organization is on the Free plan today.
- A user checks a file with `gh attestation verify FILE -R McIndi/mast`.

### Azure Artifact Signing (called Trusted Signing before the rename) for Windows binaries

- It signs Windows files (Authenticode) with a certificate that Microsoft manages and validates. The GitHub action runs only on Windows runners. Sources: [Azure, What is Artifact Signing](https://learn.microsoft.com/en-us/azure/artifact-signing/overview), [Azure/artifact-signing-action](https://github.com/Azure/artifact-signing-action).
- Price. The [Azure pricing page](https://azure.microsoft.com/en-us/pricing/details/artifact-signing/) shows a dash where the price goes, and says to use the pricing calculator. I read the figures from [Azure retail prices API](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Trusted%20Signing%27) (service name "Trusted Signing", USD, effective 2024-06-01):

  | Tier | Per month | Signatures per month | Certificate profiles |
  |---|---|---|---|
  | Basic | 9.99 USD | 5,000 | 1 of each type |
  | Premium | 99.99 USD | 100,000 | 10 of each type |

  Each signature over the quota costs 0.005 USD. So the "about $10 a month" figure is right for Basic, as the API reports it. Not confirmed on the pricing page or in the calculator. Taxes and any agreement with Microsoft can change it, so treat it as unchecked for a quote.
- Eligibility. Public trust certificates are for organizations in the United States, Canada, the European Union, the United Kingdom, Australia, New Zealand, Japan, South Korea, Singapore, Switzerland, Norway and Israel. Free, trial and sponsored Azure subscriptions do not work. Identity validation takes 1 to 30 business days. Source: [Azure, Artifact Signing quickstart](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) and [FAQ](https://learn.microsoft.com/en-us/azure/artifact-signing/faq).
- Needs: an Azure subscription (a paid account), a Microsoft Entra tenant and a validated identity for McIndi Solutions, LLC. Nobody has set these up.
- Which files: MAST ships zip bundles, not an MSI or an EXE installer. The Windows executables are inside the zip (the launchers of the console scripts, and the bundled Python from python-build-standalone). Whether to sign them, and which, is open. Unchecked: whether the bundled Python executables are already signed by their upstream.

## Recommendation

1. Keep GitHub attestations. They exist, they cost nothing on a public repository, and they cover installers and images.
2. Do not add cosign now. It would sign the same files with the same public log. Add it only if a customer asks for `cosign verify`.
3. Use PyPI trusted publishing if and when the wheel goes to PyPI.
4. Decide on Azure Artifact Signing when Grant knows whether Windows users see SmartScreen or policy blocks. It is the only option here that needs a paid account and a company identity check.

## Draft workflow

`.github/workflows/signing-draft.yml` is a draft behind `workflow_dispatch`. It:

- downloads the files of a published release and runs `gh attestation verify` on each installer (read only),
- has a job for cosign that runs only when the repository variable `SIGNING_ENABLED` is `true`, and only prints what it would do and fails. The variable is not set. The Azure step is a comment: the workflow has no step that can sign a Windows file. It would use OIDC and repository variables, no secrets.

Nothing in it signs a file today, and `release.yml` does not call it. The action in it is pinned by commit SHA: `sigstore/cosign-installer` v4.1.4. The outline of the Azure step names `Azure/artifact-signing-action` v2.0.0 (`c7ab2a863ab5f9a846ddb8265964877ef296ee82`).

## Unchecked

- Azure price on the pricing page and in the calculator (the figures above come from the retail prices API).
- Sigstore usage limits and uptime.
- PyPI attestations from a private repository.
- GitHub plan limits on a page of GitHub Docs (the README of actions/attest states them).
- Whether bundled Python executables are signed upstream.
