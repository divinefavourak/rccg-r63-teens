# 05 — Hierarchy bootstrap

The church tree — National → Region → Province → Zone → Area → Parish — is the
backbone the whole product scopes against: content visibility, event audiences,
RBAC subtrees, analytics. Until it exists, scoping has nothing to evaluate and
falls open (everyone sees everything).

The production audit found **zero nodes**. This runbook builds them.

---

## Two ways to build the tree

### A. Derive it from existing users (production)

```bash
python manage.py derive_hierarchy
```

Reads every user's `province` / `zone` / `area` / `parish` fields and builds the
nodes they imply under the default region (below), creating one primary membership per user at the
deepest node their data reaches. It does this once per user: someone who already
has a membership, current or ended, is skipped, so running it again (it runs on
every deploy) does not undo a move or a revoked role made in the Console. Users
with no province land in an **"Unassigned"**
province bucket under the region — a real, visible place, not a null.

Idempotent (`get_or_create` throughout), so re-running after correcting a user's
parish just adds the missing node and moves nobody unexpectedly.

Options:

```bash
python manage.py derive_hierarchy --dry-run                 # build, report, roll back
python manage.py derive_hierarchy --region-name "Region 63" # the region to build under (required on an empty database)
```

### B. Build it explicitly (fresh install / new region)

With no user data to derive from, create nodes from a shell:

```python
from hierarchy import services
from hierarchy.models import NodeType

national = services.create_root('RCCG National')
region   = services.add_child(national, NodeType.REGION,   'Region 63')
prov9    = services.add_child(region,   NodeType.PROVINCE, 'Lagos Province 9')
zone     = services.add_child(prov9,    NodeType.ZONE,     'Zone 1')
area     = services.add_child(zone,     NodeType.AREA,     'Area A')
parish   = services.add_child(area,     NodeType.PARISH,   'Parish A')
```

`add_child` validates that the child type is legal under the parent (you cannot
hang a Parish directly off a Region), so a malformed tree fails at build time.

### C. Add zones, areas and parishes from a list

`derive_hierarchy` only goes as deep as users' profiles do. In production that
was provinces: nobody had a zone or a parish on file. The app's sign-up asks a
teen for their zone and parish, so those levels need loading from a list the
region supplies.

```bash
python manage.py import_hierarchy parishes.csv --dry-run   # report, save nothing
python manage.py import_hierarchy parishes.csv
```

```csv
province,zone,area,parish
Lagos Province 9,Holiness Zone,Agege Area,RCCG Holiness Assembly
```

Provinces must already exist; an unknown one is reported and skipped, and the
command lists the provinces the region does have. On a database whose region has
no provinces yet, add `--create-provinces` and the ones the file names are
created:

```bash
python manage.py import_hierarchy parishes.csv --create-provinces --dry-run
python manage.py import_hierarchy parishes.csv --create-provinces
```

Leave the flag off in production once the provinces exist, so a misspelt
province in a list is reported and not turned into a new one.

For a **test** database there is a made-up tree at
`backend/hierarchy/sample_data/region63_sample_tree.csv`: 79 zones, 237 areas
and 474 parishes under the seven provinces. The names are fictional. Never load
it into production; teens choosing a parish at sign-up would be offered them.

Names
match ignoring case and spacing, so the file can be re-run safely, but two
spellings of one church become two parishes. Clean the list first. Do not build
it from the free text on old event tickets: most of those rows say "Coordinator
Upload", and the rest spell the same parish several ways.

The "Unassigned" province is a holding bucket for members with no province on
file. It is never offered in the sign-up picker and cannot be imported into.

CSV import in the Console is a documented V1 feature
(`docs/07-feature-specifications.md` §3); this command is the path until it ships.

---

## Adding a region

A region is a node directly under the national node. Nothing in the code is
tied to one region: sign-up, event registration and every province picker read
the tree.

1. **Create it.** In the Console, Hierarchy → **Add region** (top of the page).
   It is there for a Super Admin, a National Coordinator or a superuser: the
   permission needed is `hierarchy.manage` on the national node. A Regional
   Coordinator sees the national node greyed out and is told who can add one.
2. **Load its provinces, zones, areas and parishes**, by hand in the Console or
   from the region's list:

   ```bash
   python manage.py import_hierarchy region12.csv --region-name "Region 12" --create-provinces --dry-run
   python manage.py import_hierarchy region12.csv --region-name "Region 12" --create-provinces
   ```

   Province names must be different across all regions: accounts and
   registrations store a province by its name. A name already used in another
   region is refused in the Console and skipped by the import.
3. **Appoint its leaders:**
   `python manage.py grant_role <username> regional_coordinator "Region 12"`.
   They appoint everyone below from the Console.
4. **Set `DEFAULT_REGION_NAME`** on the server. `derive_hierarchy` runs on every
   deploy and needs to know which region holds the *Unassigned* bucket and any
   province it has not seen. A province already in the tree is used wherever it
   is. With several regions and no setting, those people are reported and left
   for the Console instead of being guessed into a region.

Renaming a province in the Console updates every account, profile,
registration and ticket that names it.

## The rule the tree must obey

Node types must nest in order: `national > region > province > zone > area >
parish`. `department` hangs off the appropriate unit. The service layer enforces
this; do not `INSERT` nodes directly.

## After building

Users need memberships (placed automatically by `derive_hierarchy`, manually via
`identity.authorization.set_membership` when building explicitly), and leaders need
role assignments — see [04 — RBAC bootstrap](04-rbac-bootstrap.md).

## Verification

```bash
python manage.py verify_deployment    # "hierarchy exists" and "memberships exist"
python manage.py grant_role --list     # prints the tree, indented, to eyeball it
```

- [ ] One national root, at least one region.
- [ ] `verify_deployment` shows `hierarchy exists: OK` and `memberships exist: OK`.
- [ ] The `derive_hierarchy` summary line shows the expected node / membership
      counts and an acceptable `unresolved` count.

## Moving a parish between areas

Re-scopes its members automatically (`docs/07` §3). Use `services.move_node(node,
new_parent)` — never re-point `path` by hand; treebeard maintains it.
