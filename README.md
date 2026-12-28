# A small peer graph exceeds the v13 lockfile limit

One additional peer on [`top`](packages/top/package.json) raises its expanded description from 4,096 to 4,097 bindings. pnpm can write the graph in v9. Both a fresh v13 install and conversion from v9 fail.

On pnpm 12 you can [stay on v9](#workaround-on-pnpm-12) or [try the patch that shortens v13 references](#proposed-fix).

## Reproduce

Use pnpm 12.31.0. All packages are local directories. The workspace starts without a lockfile and leaves `dedupePeers` unset.

```sh
git clone https://github.com/Sec-ant/pnpm-v13-peer-bindings-repro.git
cd pnpm-v13-peer-bindings-repro
pnpm install --offline --lockfile-only --ignore-scripts
```

The command exits with code 1.

```text
ERR_PNPM_NEXT_LOCKFILE_NOT_REPRESENTABLE
a peer reference expands to more than 4096 bindings
```

## Change one peer

Remove the `base` entry from [packages/top/package.json](packages/top/package.json). Leave the rest of the manifest unchanged.

```diff
   "peerDependencies": {
-    "p11": "*",
-    "base": "*"
+    "p11": "*"
   }
```

Repeat the install. It succeeds. To test migration on pnpm 12, start with a fresh clone, change [the format](pnpm-workspace.yaml) to `v9` and run the install. Switch back to `v13` and repeat with the v9 lockfile in place.

| Peers of top | Expanded bindings | Fresh v9 | v9 to v13 | Fresh v13 |
| --- | ---: | --- | --- | --- |
| `p11` | 4,096 | Pass | Pass | Pass |
| `p11` and `base` | 4,097 | Pass | Exit 1 | Exit 1 |

This boundary reproduces on pnpm 12.29.0, 12.30.0, 12.30.1 and 12.31.0. The fresh v13 case also reproduces on 13.0.0-alpha.0.

## Why 14 dependency names reach this limit

[Host 1](host-1/package.json) provides `base@1.0.0` and [host 2](host-2/package.json) provides `base@2.0.0`. Both also provide `p00` through `p11` and `top`. Each level declares `base` and all preceding levels as peers.

The [v13 writer](https://github.com/pnpm/pnpm/blob/v12.31.0/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs#L25-L58) counts the same provider again along each path. [`p00`](packages/p00/package.json) contributes one binding. The next levels contribute 3, 7 and 15. Each count doubles and adds one, reaching 4,095 at [`p11`](packages/p11/package.json). The reference to `p11` adds one binding. Referencing `base` directly adds one more.

pnpm should be able to preserve both peer contexts without expanding every path to every shared provider. The [4,096 limit](https://github.com/pnpm/pnpm/blob/v12.31.0/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs#L104-L134) applies to one expanded reference.

## Workaround on pnpm 12

On pnpm 12, keep this graph on v9. In [pnpm-workspace.yaml](pnpm-workspace.yaml) change only the format.

```diff
 lockfile:
-  format: v13
+  format: v9
```

The unchanged graph then passes both lockfile generation and an offline frozen install. Removing `base` from `top` is useful for testing the boundary, but changes the dependency contract. Raising `peersSuffixMaxLength` to 262144 still reproduced the v13 error.

## Proposed fix

[pnpm/pnpm#19390](https://github.com/pnpm/pnpm/issues/19390) documents the failing boundary. [PR #19397](https://github.com/pnpm/pnpm/pull/19397) covers both new lockfiles and conversions from v9.

**Shorten the `with` map when it can still identify the right snapshot.** Keep the 4,096-binding budget, the nesting limit and the writer's round-trip check.

The [reader](https://github.com/pnpm/pnpm/blob/b5cc5461612fcf75c9e6cb286a670fa4fb19f0d8/pnpm/crates/lockfile/src/next_format/read/choose.rs#L57-L94) already supports partial descriptions. In this example, the two copies of `top` have different `base` providers. Naming `base` alone distinguishes the copies. All dependency edges remain in the snapshots.

First compare the versions or local references that every variant binds. If each combination is unique, keep just those plain bindings in the description. This also handles a workspace where it takes two peer versions together to tell the variants apart.

For nested peers, use a provider only when every variant binds a different provider and those providers can already be distinguished. Propagate that result one level at a time, skipping cycle cuts. Apply each round's choices together and use a stable name order to break ties.

Where neither test proves that a shorter description suffices, retain the full description. A graph requiring several nested peers together may still exceed the budget.

The patched CLI passed fresh generation, v9 conversion, a second resolution and an offline frozen install. Following `top → p11 → p00 → base` still reached version `1.0.0` from host 1 and `2.0.0` from host 2.

| Original expansion | Unmodified v13 file | Patched v13 file |
| --- | ---: | ---: |
| 4,096 bindings | 2,667,919 bytes | 13,177 bytes |
| 4,097 bindings | Write failed | 12,979 bytes |

The extra `base` peer makes the second file slightly smaller because it identifies `top` directly. I also checked a deeper variant and a four-host control using all four combinations of two peer versions. Each host kept its own providers after a frozen install. A chain exceeding 32 nested references still hit the depth limit.

<details>
<summary>View the patch and regression tests</summary>

This diff matches [`49970a29bf`](https://github.com/pnpm/pnpm/commit/49970a29bfc5ac7cd193390f6b2ee9c9ac70b5af) against [`b5cc546161`](https://github.com/pnpm/pnpm/commit/b5cc5461612fcf75c9e6cb286a670fa4fb19f0d8). To check it against that base, save it as `v13-peer-expansion.patch` with a final newline and run `git apply --check v13-peer-expansion.patch`.

```diff
diff --git a/.changeset/compact-v13-peer-references.md b/.changeset/compact-v13-peer-references.md
new file mode 100644
index 0000000000..dbbf29cc3e
--- /dev/null
+++ b/.changeset/compact-v13-peer-references.md
@@ -0,0 +1,5 @@
+---
+"pnpm": patch
+---
+
+Fixed `pnpm install` failing to write a v13 lockfile when many packages shared the same nested peer dependencies [#19390](https://github.com/pnpm/pnpm/issues/19390).
diff --git a/pnpm/crates/cli/tests/suite/lockfile_format_v13.rs b/pnpm/crates/cli/tests/suite/lockfile_format_v13.rs
index fddaba0140..8d79aa7a46 100644
--- a/pnpm/crates/cli/tests/suite/lockfile_format_v13.rs
+++ b/pnpm/crates/cli/tests/suite/lockfile_format_v13.rs
@@ -23,6 +23,8 @@ use std::{
     process::Command,
 };

+mod peer_expansion;
+
 #[test]
 fn install_writes_the_v13_lockfile_and_a_frozen_install_reads_it() {
     let CommandTempCwd { root, workspace, .. } = CommandTempCwd::init().add_mocked_registry();
diff --git a/pnpm/crates/cli/tests/suite/lockfile_format_v13/peer_expansion.rs b/pnpm/crates/cli/tests/suite/lockfile_format_v13/peer_expansion.rs
new file mode 100644
index 0000000000..ed07f79767
--- /dev/null
+++ b/pnpm/crates/cli/tests/suite/lockfile_format_v13/peer_expansion.rs
@@ -0,0 +1,97 @@
+use super::install_and_read_lockfile;
+use crate::_utils::{
+    ManifestDeps,
+    WorkspaceFixture,
+    read_manifest,
+    resolve_node_modules_package,
+    set_version,
+    write_manifest_value,
+    write_project_manifest,
+};
+use pnpm_lockfile::LockfileFormat;
+use serde_json::json;
+use std::fs;
+
+#[test]
+fn shared_providers_round_trip_in_fresh_and_converted_lockfiles() {
+    for first_peer in ["base", "adapter"] {
+        let existing = shared_providers(first_peer);
+        let original = install_and_read_lockfile(&existing.workspace);
+        for fixture in [existing, shared_providers(first_peer)] {
+            fixture.append_workspace_yaml("lockfile:\n  format: v13\n");
+            let restored = install_and_read_lockfile(&fixture.workspace);
+            assert_eq!(restored.lockfile_version, LockfileFormat::V13.version());
+            dbg!(&restored.importers, &original.importers);
+            assert_eq!(restored.importers, original.importers);
+            dbg!(&restored.snapshots, &original.snapshots);
+            assert_eq!(restored.snapshots, original.snapshots);
+            fixture.run(["install", "--offline", "--frozen-lockfile"]);
+            assert_installed_base_versions(&fixture, first_peer);
+        }
+    }
+}
+
+fn assert_installed_base_versions(fixture: &WorkspaceFixture, first_peer: &str) {
+    let chain: &[&str] = if first_peer == "adapter" {
+        &["top", "layer-11", "layer-0", "adapter", "base"]
+    } else {
+        &["top", "layer-11", "layer-0", "base"]
+    };
+    for (host, expected) in [("host-1", "1.0.0"), ("host-2", "2.0.0")] {
+        let mut dir = fixture.workspace.join("packages").join(host);
+        for name in chain {
+            let linked = resolve_node_modules_package(&dir, name)
+                .unwrap_or_else(|| panic!("missing {name} from {}", dir.display()));
+            dir = fs::canonicalize(linked).unwrap();
+        }
+        assert_eq!(read_manifest(&dir)["version"], expected, "{host}");
+    }
+}
+
+fn shared_providers(first_peer: &str) -> WorkspaceFixture {
+    let fixture = WorkspaceFixture::new();
+    fixture.write_root_manifest("root", ManifestDeps::default());
+    let mut deps = json!({});
+    let mut peers = json!({first_peer: "*"});
+    if first_peer == "adapter" {
+        write_project_manifest(
+            &fixture.workspace.join("adapter"),
+            "adapter",
+            ManifestDeps { peer: &[("base", "*")], ..Default::default() },
+        );
+        deps["adapter"] = json!("file:../../adapter");
+    }
+
+    // Each layer depends on all earlier ones. Expanding every path doubles
+    // the size at every step, even when a single provider identifies the host.
+    for level in 0..12 {
+        let name = format!("layer-{level}");
+        let dir = fixture.workspace.join(&name);
+        fs::create_dir(&dir).unwrap();
+        write_manifest_value(
+            &dir,
+            &json!({
+                "name": name, "version": "1.0.0", "peerDependencies": peers,
+            }),
+        );
+        deps[&name] = json!(format!("file:../../{name}"));
+        peers[&name] = json!("*");
+    }
+    write_project_manifest(
+        &fixture.workspace.join("top"),
+        "top",
+        ManifestDeps { peer: &[(first_peer, "*"), ("layer-11", "*")], ..Default::default() },
+    );
+    deps["top"] = json!("file:../../top");
+    for major in [1, 2] {
+        let base = fixture.workspace.join(format!("base-{major}"));
+        write_project_manifest(&base, "base", ManifestDeps::default());
+        set_version(&base, &format!("{major}.0.0"));
+        deps["base"] = json!(format!("file:../../base-{major}"));
+        let name = format!("host-{major}");
+        let host = fixture.workspace.join("packages").join(&name);
+        fs::create_dir_all(&host).unwrap();
+        write_manifest_value(&host, &json!({"name": name, "dependencies": deps}));
+    }
+    fixture
+}
diff --git a/pnpm/crates/lockfile/src/next_format/write/snapshots.rs b/pnpm/crates/lockfile/src/next_format/write/snapshots.rs
index 8606b16d5b..c99f48c294 100644
--- a/pnpm/crates/lockfile/src/next_format/write/snapshots.rs
+++ b/pnpm/crates/lockfile/src/next_format/write/snapshots.rs
@@ -300,6 +300,7 @@ impl<'a> Snapshots<'a> {
         let components = binding_components(&by_package);
         let mut snapshots =
             Snapshots { by_package, index, varying, named: HashMap::new(), components };
+        snapshots.select_distinguishing_peers();
         for key in snapshots.index.keys().copied() {
             let named = snapshots.naming_bindings_in(key, &mut NamingBudget::default())?;
             snapshots.named.insert(key, named);
diff --git a/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs b/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs
index 301b7f143a..bdd55f0a41 100644
--- a/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs
+++ b/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs
@@ -17,11 +17,66 @@ use crate::{
     SnapshotDepRef,
 };
 use std::collections::{
+    BTreeMap,
     HashMap,
     HashSet,
 };

+const MAX_NESTED_REFERENCES: usize = 32;
+
 impl Snapshots<'_> {
+    /// Shorten peer references only when the retained bindings still
+    /// distinguish every snapshot of the package.
+    pub(super) fn select_distinguishing_peers(&mut self) {
+        let mut pending: Vec<_> = self.varying
+            .iter()
+            .enumerate()
+            .filter(|(_, group)| !group.distinguished && !group.unique_providers.is_empty())
+            .map(|(index, _)| index)
+            .collect();
+        for _ in 1..MAX_NESTED_REFERENCES {
+            let choices: Vec<_> = pending
+                .iter()
+                .filter_map(|&index| self.distinguishing_provider(index))
+                .collect();
+            if choices.is_empty() {
+                break;
+            }
+            // Apply a complete round together so package order cannot decide a tie.
+            for (index, name) in choices {
+                let group = &mut self.varying[index];
+                group.names.retain(|peer| *peer == name);
+                group.distinguished = true;
+            }
+            pending.retain(|&index| !self.varying[index].distinguished);
+        }
+    }
+
+    fn distinguishing_provider(&self, index: usize) -> Option<(usize, PkgName)> {
+        let snapshots = &self.by_package[index].1;
+        self.varying[index].unique_providers
+            .iter()
+            .find(|name| {
+                snapshots
+                    .iter()
+                    .all(|entry| self.named_by_provider(entry, name))
+            })
+            .map(|name| (index, name.clone()))
+    }
+
+    fn named_by_provider(&self, snapshot: &Snapshot<'_>, name: &PkgName) -> bool {
+        let Some((_, reference)) = snapshot
+            .bindings()
+            .find(|(peer, _)| *peer == name)
+        else {
+            return false;
+        };
+        let Some(target) = reference.resolve(name) else { return false };
+        let Some(&(package, _)) = self.index.get(&target) else { return false };
+        self.varying[package].distinguished
+            && self.binding_needs_nested(snapshot.key, name, reference)
+    }
+
     pub(super) fn naming_bindings_in(
         &self,
         target: &PackageKey,
@@ -86,19 +141,74 @@ pub(super) fn varying_bindings(snapshots: &[Snapshot<'_>]) -> BindingVariation {
         }
     }
     let mut variation = BindingVariation::default();
-    for (name, (bound, count)) in values {
-        if bound.len() > 1 || count < snapshots.len() {
-            variation.names.insert(name.clone());
-        }
-        variation.nested.extend(ambiguous_versions(bound).map(|version| (name.clone(), version)));
+    let plain = values
+        .into_iter()
+        .filter_map(|(name, (bound, count))| {
+            variation.record_peer(name, bound, count, snapshots.len())
+        })
+        .collect();
+    variation.distinguished = versions_distinguish(snapshots, &plain);
+    if variation.distinguished && !variation.nested.is_empty() {
+        variation.names = plain;
     }
+    variation.unique_providers.sort_unstable_by(|left, right| {
+        left.as_parts().cmp(&right.as_parts())
+    });
     variation
 }

+fn versions_distinguish(snapshots: &[Snapshot<'_>], names: &HashSet<PkgName>) -> bool {
+    if names.is_empty() {
+        return false;
+    }
+    let mut seen = HashSet::new();
+    snapshots
+        .iter()
+        .all(|snapshot| {
+            let versions: BTreeMap<_, _> = snapshot
+                .bindings()
+                .filter(|(name, _)| names.contains(*name))
+                .map(|(name, reference)| (name.as_parts(), without_groups(reference)))
+                .collect();
+            versions.len() == names.len() && seen.insert(versions)
+        })
+}
+
 #[derive(Default)]
 pub(super) struct BindingVariation {
     pub(super) names: HashSet<PkgName>,
     nested: HashSet<(PkgName, SnapshotDepRef)>,
+    distinguished: bool,
+    unique_providers: Vec<PkgName>,
+}
+
+impl BindingVariation {
+    /// Record the variants and return the peer if its plain version can
+    /// identify its provider in every snapshot.
+    fn record_peer(
+        &mut self,
+        name: &PkgName,
+        bound: HashSet<SnapshotDepRef>,
+        count: usize,
+        total: usize,
+    ) -> Option<PkgName> {
+        let distinct = bound.len();
+        if distinct == 1 && count >= total {
+            return None;
+        }
+        self.names.insert(name.clone());
+        let mut ambiguous = ambiguous_versions(bound).peekable();
+        if count == total {
+            if ambiguous.peek().is_none() {
+                return Some(name.clone());
+            }
+            if distinct == count {
+                self.unique_providers.push(name.clone());
+            }
+        }
+        self.nested.extend(ambiguous.map(|version| (name.clone(), version)));
+        None
+    }
 }

 pub(super) struct NamingBudget {
@@ -115,9 +225,9 @@ impl Default for NamingBudget {
 impl NamingBudget {
     fn enter(&mut self, target: &PackageKey) -> Result<(), NextFormatError> {
         // Each level adds a reference and a `with` map; leave room for the document's containers.
-        if self.visiting.len() >= 32 {
+        if self.visiting.len() >= MAX_NESTED_REFERENCES {
             return Err(NextFormatError::NotRepresentable {
-                detail: "peer bindings exceed 32 nested references".to_string(),
+                detail: format!("peer bindings exceed {MAX_NESTED_REFERENCES} nested references"),
             });
         }
         self.visiting.insert(target.clone());
```

</details>
