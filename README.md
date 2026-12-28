# A small peer graph exceeds the v13 lockfile limit

One additional peer on [`top`](packages/top/package.json) raises its expanded description from 4,096 to 4,097 bindings. pnpm can write the graph in v9. Both a fresh v13 install and conversion from v9 fail.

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
