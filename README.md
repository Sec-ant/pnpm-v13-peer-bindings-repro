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
<summary>View the candidate patch for pnpm</summary>

This is a candidate source change for [pnpm/pnpm at `b5cc546161`](https://github.com/pnpm/pnpm/commit/b5cc5461612fcf75c9e6cb286a670fa4fb19f0d8). To inspect it in that checkout, save the diff with a final newline as `v13-peer-expansion.patch` and run `git apply --check v13-peer-expansion.patch`.

```diff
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
index 301b7f143a..9b64b83624 100644
--- a/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs
+++ b/pnpm/crates/lockfile/src/next_format/write/snapshots/naming.rs
@@ -17,11 +17,61 @@ use crate::{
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
+    /// Start with unique versions. Prove one more level at a time so a
+    /// shared provider can identify its parents without expanding every path.
+    pub(super) fn select_distinguishing_peers(&mut self) {
+        let mut pending: Vec<_> = self.varying
+            .iter()
+            .enumerate()
+            .filter(|(_, group)| {
+                !group.distinguished && !group.unique_providers.is_empty()
+            })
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
+            .find(|name| snapshots.iter().all(|entry| self.named_by_provider(entry, name)))
+            .map(|name| (index, name.clone()))
+    }
+
+    fn named_by_provider(&self, snapshot: &Snapshot<'_>, name: &PkgName) -> bool {
+        let Some((_, reference)) = snapshot.bindings().find(|(peer, _)| *peer == name) else {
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
@@ -86,19 +136,52 @@ pub(super) fn varying_bindings(snapshots: &[Snapshot<'_>]) -> BindingVariation {
         }
     }
     let mut variation = BindingVariation::default();
+    let mut plain = HashSet::new();
     for (name, (bound, count)) in values {
         if bound.len() > 1 || count < snapshots.len() {
             variation.names.insert(name.clone());
         }
-        variation.nested.extend(ambiguous_versions(bound).map(|version| (name.clone(), version)));
+        let distinct = bound.len();
+        let mut ambiguous = ambiguous_versions(bound).peekable();
+        if count == snapshots.len() && distinct > 1 {
+            if ambiguous.peek().is_none() {
+                plain.insert(name.clone());
+            } else if distinct == count {
+                variation.unique_providers.push(name.clone());
+            }
+        }
+        variation.nested.extend(ambiguous.map(|version| (name.clone(), version)));
     }
+    variation.distinguished = versions_distinguish(snapshots, &plain);
+    if variation.distinguished && !variation.nested.is_empty() {
+        variation.names = plain;
+    }
+    variation.unique_providers
+        .sort_unstable_by(|left, right| left.as_parts().cmp(&right.as_parts()));
     variation
 }

+fn versions_distinguish(snapshots: &[Snapshot<'_>], names: &HashSet<PkgName>) -> bool {
+    if names.is_empty() {
+        return false;
+    }
+    let mut seen = HashSet::new();
+    snapshots.iter().all(|snapshot| {
+        let versions: BTreeMap<_, _> = snapshot
+            .bindings()
+            .filter(|(name, _)| names.contains(*name))
+            .map(|(name, reference)| (name.as_parts(), without_groups(reference)))
+            .collect();
+        versions.len() == names.len() && seen.insert(versions)
+    })
+}
+
 #[derive(Default)]
 pub(super) struct BindingVariation {
     pub(super) names: HashSet<PkgName>,
     nested: HashSet<(PkgName, SnapshotDepRef)>,
+    distinguished: bool,
+    unique_providers: Vec<PkgName>,
 }

 pub(super) struct NamingBudget {
@@ -115,9 +198,9 @@ impl Default for NamingBudget {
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
