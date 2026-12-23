# gdt-lobal-market-radar — public engineering backup

This branch is a deliberately restricted source/specification snapshot. It is not a market report, data distribution, active deployment, or complete private research history. The existing public main branch is its only historical base; no private research parent or prior result commits are included.

The immutable production v4.2 specification, approved V1.2 study specification, frozen parameter JSON and 17-item experiment registry are copied byte-for-byte. M5 and real trading are not authorized. The study remains locked. Results, raw data, private data grants, contact/exposure records, data hashes and observation-specific recovery scripts or evidence are intentionally absent. Lack of an input is a blocker, not permission to reproduce or reacquire protected data. Some source paths and test helpers deliberately refer to omitted private inputs. This branch is therefore an engineering snapshot, not a runnable complete research archive.

No executable GitHub Actions workflow, Pages content, remote credential or live deployment is included. Public repository access is not a data licence. Source rights and production/publication permissions must be verified separately; permitted methods cannot be inferred from a downloaded source file.

## Recovery (offline or authorized local use)

Verify the supplied dedicated bundle's SHA-256 against its privately delivered audit, then clone only the named branch with Git. Do not fetch or merge the private research history into this public branch. Clone the audited bundle using:

```powershell
git clone --single-branch --branch public-backup/v4.2-code <bundle-file> gdt-radar-public
cd gdt-radar-public
git fsck --full --strict
git log -2 --oneline
git remote set-url origin https://github.com/fuyu339/gdt-lobal-market-radar.git
```

Only after rights, the exact commit, and security review are confirmed and a safe credential mechanism is available, use the ordinary Git credential prompt (no credentials in files or commands). If the branch already exists on the remote, compare its SHA and ancestry first, and stop on divergence. The intended non-force refspec is:

```powershell
git push origin refs/heads/public-backup/v4.2-code:refs/heads/public-backup/v4.2-code
git ls-remote --heads origin refs/heads/public-backup/v4.2-code
```

Do not push main, tags, a mirror, an all-branch bundle, or private evidence. Do not use force. This does not modify existing Pages or automation. After checkout, use only synthetic fixture testing unless separately authorized research inputs are present in the proper private environment. The complete private research archive remains a separate authorized delivery.
