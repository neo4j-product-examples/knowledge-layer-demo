-- =============================================================================
-- Knowledge Layer Demo -- Nordtrell Shipbuilding / Hull 14 / ECP-2291
-- Databricks load script: production data (Unity Catalog / Delta)
-- =============================================================================
-- This is the "dark blue" Production Virtual Graph source. It holds the
-- shipyard's operational data: hulls, modules, bill of materials, parts,
-- suppliers and sub-tier suppliers, castings, purchase orders, inventory,
-- supplier quotes, supplier alerts. Nothing here is copied into Neo4j.
--
-- NOT in this script (they live in Neo4j, per the demo narrative):
--   * the parsed ECP-2291 PDF (orange)
--   * contract / quality requirements such as QA-07 (light blue)
--   * decision history, e.g. ECP-1874 and ECP-2033 (purple)
--
-- HOW TO RUN
-- Paste the whole file into the Databricks SQL Editor (any SQL warehouse) and
-- run top to bottom. Data is embedded as INSERT...VALUES; no file upload.
-- It only touches neo4j_databricks_isv.nordtrell_shipbuilding. It does not
-- create a catalog and does not touch any other schema.
--
-- DATES ARE RELATIVE TO TODAY (current_date()) so the demo numbers always hold:
--   Module 4 integration milestone ....... today + 19 days
--   Original valve (Halvorsen) delivery .. today + 41 days  (22 days late)
--   Substitute valve (Ridgeway) quote .... 9-day lead time
--   Independent material verification .... 5 days  (9 + 5 = 14 < 19)
--
-- THE STORY ENCODED IN THE DATA
--   ECP-2291 proposes substituting valve 4410-A (Halvorsen, $36,100) with
--   4410-B (Ridgeway, $38,400). Looks like an easy yes. But:
--     Hull 14 -> Module 4 -> valve 4410-B -> Ridgeway Flow Controls (tier 1)
--       -> Tidewater Foundry (tier 2, casts the bronze) -> Alert 2026-0417
--   Tidewater also cast three OTHER parts on Hull 14:
--     3320-A gate valve  (Module 4, in stores)
--     3325-A check valve (Module 4, in stores)
--     5107-C fitting     (Module 6, already INSTALLED)
--   The original supplier's castings come from Calder, which is clean, so the
--   problem is only visible by following supplier -> sub-tier supplier -> alert.
--
-- FOREIGN KEYS: Unity Catalog PK/FK constraints are informational (not
-- enforced) but let a Virtual Graph tool infer nodes and relationships.
-- =============================================================================

USE CATALOG neo4j_databricks_isv;
USE SCHEMA nordtrell_shipbuilding;

-- ---------------------------------------------------------------------------
-- 1. Tables (Delta, managed). Created in dependency order.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE TABLE hulls (
    hull_id        STRING NOT NULL,
    hull_name      STRING,
    hull_number    INT,
    ship_class     STRING,
    status         STRING,
    delivery_date  DATE,
    CONSTRAINT pk_hulls PRIMARY KEY (hull_id)
) USING DELTA;

CREATE OR REPLACE TABLE modules (
    module_id                   STRING NOT NULL,
    hull_id                     STRING NOT NULL,
    module_number               INT,
    module_name                 STRING,
    status                      STRING,
    integration_milestone_date  DATE,
    CONSTRAINT pk_modules PRIMARY KEY (module_id),
    CONSTRAINT fk_modules_hull FOREIGN KEY (hull_id) REFERENCES hulls (hull_id)
) USING DELTA;

CREATE OR REPLACE TABLE suppliers (
    supplier_id    STRING NOT NULL,
    supplier_name  STRING,
    tier           INT,
    supplier_type  STRING,
    city           STRING,
    state          STRING,
    status         STRING,
    CONSTRAINT pk_suppliers PRIMARY KEY (supplier_id)
) USING DELTA;

-- Sub-tier edges: buyer_supplier_id buys material from sub_supplier_id.
CREATE OR REPLACE TABLE supplier_relationships (
    relationship_id    STRING NOT NULL,
    buyer_supplier_id  STRING NOT NULL,
    sub_supplier_id    STRING NOT NULL,
    material_supplied  STRING,
    CONSTRAINT pk_supplier_relationships PRIMARY KEY (relationship_id),
    CONSTRAINT fk_rel_buyer FOREIGN KEY (buyer_supplier_id) REFERENCES suppliers (supplier_id),
    CONSTRAINT fk_rel_sub FOREIGN KEY (sub_supplier_id) REFERENCES suppliers (supplier_id)
) USING DELTA;

CREATE OR REPLACE TABLE parts (
    part_id            STRING NOT NULL,
    part_number        STRING,
    description        STRING,
    category           STRING,
    pressure_boundary  BOOLEAN,
    supplier_id        STRING,
    unit_cost          DECIMAL(12,2),
    CONSTRAINT pk_parts PRIMARY KEY (part_id),
    CONSTRAINT fk_parts_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
) USING DELTA;

-- Engineering-declared form/fit/function equivalents.
CREATE OR REPLACE TABLE part_equivalents (
    equivalence_id       STRING NOT NULL,
    part_id              STRING NOT NULL,
    equivalent_part_id   STRING NOT NULL,
    form_fit_function    BOOLEAN,
    note                 STRING,
    CONSTRAINT pk_part_equivalents PRIMARY KEY (equivalence_id),
    CONSTRAINT fk_eq_part FOREIGN KEY (part_id) REFERENCES parts (part_id),
    CONSTRAINT fk_eq_equiv FOREIGN KEY (equivalent_part_id) REFERENCES parts (part_id)
) USING DELTA;

CREATE OR REPLACE TABLE bom_items (
    bom_id         STRING NOT NULL,
    module_id      STRING NOT NULL,
    part_id        STRING NOT NULL,
    quantity       INT,
    status         STRING,
    required_date  DATE,
    CONSTRAINT pk_bom_items PRIMARY KEY (bom_id),
    CONSTRAINT fk_bom_module FOREIGN KEY (module_id) REFERENCES modules (module_id),
    CONSTRAINT fk_bom_part FOREIGN KEY (part_id) REFERENCES parts (part_id)
) USING DELTA;

CREATE OR REPLACE TABLE part_castings (
    casting_id          STRING NOT NULL,
    part_id             STRING NOT NULL,
    foundry_supplier_id STRING NOT NULL,
    heat_lot            STRING,
    material_spec       STRING,
    cert_status         STRING,
    CONSTRAINT pk_part_castings PRIMARY KEY (casting_id),
    CONSTRAINT fk_cast_part FOREIGN KEY (part_id) REFERENCES parts (part_id),
    CONSTRAINT fk_cast_foundry FOREIGN KEY (foundry_supplier_id) REFERENCES suppliers (supplier_id)
) USING DELTA;

CREATE OR REPLACE TABLE purchase_orders (
    po_id              STRING NOT NULL,
    supplier_id        STRING NOT NULL,
    part_id            STRING NOT NULL,
    bom_id             STRING,
    quantity           INT,
    unit_cost          DECIMAL(12,2),
    order_date         DATE,
    expected_delivery  DATE,
    status             STRING,
    delay_reason       STRING,
    CONSTRAINT pk_purchase_orders PRIMARY KEY (po_id),
    CONSTRAINT fk_po_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id),
    CONSTRAINT fk_po_part FOREIGN KEY (part_id) REFERENCES parts (part_id),
    CONSTRAINT fk_po_bom FOREIGN KEY (bom_id) REFERENCES bom_items (bom_id)
) USING DELTA;

CREATE OR REPLACE TABLE supplier_quotes (
    quote_id         STRING NOT NULL,
    supplier_id      STRING NOT NULL,
    part_id          STRING NOT NULL,
    unit_price       DECIMAL(12,2),
    lead_time_days   INT,
    quote_date       DATE,
    note             STRING,
    CONSTRAINT pk_supplier_quotes PRIMARY KEY (quote_id),
    CONSTRAINT fk_quote_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id),
    CONSTRAINT fk_quote_part FOREIGN KEY (part_id) REFERENCES parts (part_id)
) USING DELTA;

CREATE OR REPLACE TABLE inventory (
    inventory_id  STRING NOT NULL,
    part_id       STRING NOT NULL,
    hull_id       STRING,
    location      STRING,
    qty_on_hand   INT,
    qty_reserved  INT,
    CONSTRAINT pk_inventory PRIMARY KEY (inventory_id),
    CONSTRAINT fk_inv_part FOREIGN KEY (part_id) REFERENCES parts (part_id),
    CONSTRAINT fk_inv_hull FOREIGN KEY (hull_id) REFERENCES hulls (hull_id)
) USING DELTA;

CREATE OR REPLACE TABLE work_orders (
    work_order_id  STRING NOT NULL,
    module_id      STRING NOT NULL,
    description    STRING,
    status         STRING,
    start_date     DATE,
    due_date       DATE,
    blocked_by_bom_id STRING,
    CONSTRAINT pk_work_orders PRIMARY KEY (work_order_id),
    CONSTRAINT fk_wo_module FOREIGN KEY (module_id) REFERENCES modules (module_id),
    CONSTRAINT fk_wo_bom FOREIGN KEY (blocked_by_bom_id) REFERENCES bom_items (bom_id)
) USING DELTA;

CREATE OR REPLACE TABLE supplier_alerts (
    alert_id      STRING NOT NULL,
    supplier_id   STRING NOT NULL,
    alert_type    STRING,
    title         STRING,
    description   STRING,
    status        STRING,
    issued_date   DATE,
    issued_by     STRING,
    CONSTRAINT pk_supplier_alerts PRIMARY KEY (alert_id),
    CONSTRAINT fk_alert_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
) USING DELTA;

CREATE OR REPLACE TABLE alert_affected_lots (
    alert_id   STRING NOT NULL,
    heat_lot   STRING NOT NULL,
    CONSTRAINT pk_alert_affected_lots PRIMARY KEY (alert_id, heat_lot),
    CONSTRAINT fk_lots_alert FOREIGN KEY (alert_id) REFERENCES supplier_alerts (alert_id)
) USING DELTA;

CREATE OR REPLACE TABLE inspection_services (
    service_id       STRING NOT NULL,
    service_name     STRING,
    duration_days    INT,
    cost             DECIMAL(12,2),
    applies_to       STRING,
    CONSTRAINT pk_inspection_services PRIMARY KEY (service_id)
) USING DELTA;

CREATE OR REPLACE TABLE approval_authority (
    role_name        STRING NOT NULL,
    max_change_cost  DECIMAL(12,2),
    note             STRING,
    CONSTRAINT pk_approval_authority PRIMARY KEY (role_name)
) USING DELTA;

-- ---------------------------------------------------------------------------
-- 2. Data
-- ---------------------------------------------------------------------------

INSERT INTO hulls VALUES
 ('H12', 'Hull 12', 12, 'Harlan-class guided-missile destroyer', 'Delivered',      DATE'2026-03-15'),
 ('H13', 'Hull 13', 13, 'Harlan-class guided-missile destroyer', 'Sea trials',     date_add(current_date(), 150)),
 ('H14', 'Hull 14', 14, 'Harlan-class guided-missile destroyer', 'In construction', date_add(current_date(), 420));

INSERT INTO modules VALUES
 ('H14-M01', 'H14', 1, 'Hull Structure',          'Integrated',      date_sub(current_date(), 120)),
 ('H14-M02', 'H14', 2, 'Propulsion',              'In integration',  date_add(current_date(), 55)),
 ('H14-M03', 'H14', 3, 'Electrical Distribution', 'In integration',  date_add(current_date(), 40)),
 ('H14-M04', 'H14', 4, 'Seawater Cooling',        'Awaiting parts',  date_add(current_date(), 19)),
 ('H14-M05', 'H14', 5, 'Combat Systems',          'Planned',         date_add(current_date(), 90)),
 ('H14-M06', 'H14', 6, 'Auxiliary Machinery',     'In integration',  date_add(current_date(), 62)),
 ('H14-M07', 'H14', 7, 'Steering and Deck',       'Planned',         date_add(current_date(), 110)),
 ('H14-M08', 'H14', 8, 'Habitability',            'Planned',         date_add(current_date(), 140));

-- Tier 1 = sells to Nordtrell. Tier 2 = sells to a tier-1 supplier.
INSERT INTO suppliers VALUES
 ('S001', 'Halvorsen Valve Works',      1, 'Valve manufacturer',   'Erie',        'PA', 'Approved'),
 ('S002', 'Ridgeway Flow Controls',     1, 'Valve manufacturer',   'Akron',       'OH', 'Approved'),
 ('S003', 'Tidewater Foundry',          2, 'Bronze foundry',       'Chesapeake',  'VA', 'Under alert'),
 ('S004', 'Calder Bronze & Alloy',      2, 'Bronze foundry',       'Pittsburgh',  'PA', 'Approved'),
 ('S005', 'Corvane Marine Fittings',    1, 'Fittings and valves',  'Norfolk',     'VA', 'Approved'),
 ('S006', 'Brightwater Pump Co',        1, 'Pumps and gearing',    'Milwaukee',   'WI', 'Approved'),
 ('S007', 'Kessler Pipe & Tube',        1, 'Piping',               'Houston',     'TX', 'Approved'),
 ('S008', 'Anchor Point Fasteners',     1, 'Fasteners',            'Cleveland',   'OH', 'Approved'),
 ('S009', 'Northgate Electric',         1, 'Electrical',           'Schenectady', 'NY', 'Approved'),
 ('S010', 'Stonebridge Steel',          1, 'Steel fabrication',    'Baltimore',   'MD', 'Approved'),
 ('S011', 'Marlow Gasket & Seal',       1, 'Seals and gaskets',    'Dayton',      'OH', 'Approved'),
 ('S012', 'Pelham Forge',               2, 'Forgings',             'Pittsburgh',  'PA', 'Approved'),
 ('S013', 'Redhook Steel Mill',         2, 'Steel plate mill',     'Gary',        'IN', 'Approved');

INSERT INTO supplier_relationships VALUES
 ('R001', 'S002', 'S003', 'Bronze castings'),
 ('R002', 'S001', 'S004', 'Bronze castings'),
 ('R003', 'S005', 'S003', 'Bronze castings'),
 ('R004', 'S006', 'S004', 'Pump casings'),
 ('R005', 'S007', 'S012', 'Forged flanges'),
 ('R006', 'S008', 'S012', 'Forged bar stock'),
 ('R007', 'S010', 'S013', 'Steel plate');

INSERT INTO parts VALUES
 ('P001', '4410-A', 'Seawater cooling isolation valve (original)',  'Valve',     true,  'S001', 36100.00),
 ('P002', '4410-B', 'Seawater cooling isolation valve (alternate)', 'Valve',     true,  'S002', 38400.00),
 ('P003', '3320-A', 'Bronze gate valve, seawater',                  'Valve',     true,  'S005', 12400.00),
 ('P004', '3325-A', 'Bronze check valve, seawater',                 'Valve',     true,  'S005',  9800.00),
 ('P005', '5107-C', 'Bronze pipe fitting, seawater',                'Fitting',   true,  'S005',  2150.00),
 ('P006', '4420-A', 'Seawater cooling pump',                        'Pump',      true,  'S006', 88500.00),
 ('P007', '4430-A', 'Seawater pipe spool',                          'Piping',    true,  'S007',  7200.00),
 ('P008', '4435-A', 'Seawater strainer',                            'Piping',    true,  'S007',  5400.00),
 ('P009', '4440-A', 'Plate heat exchanger',                         'Heat exch', false, 'S007', 61000.00),
 ('P010', '4450-A', 'Flange gasket set',                            'Seal',      false, 'S011',   820.00),
 ('P011', '4455-A', 'Fastener kit, marine grade',                   'Fastener',  false, 'S008',  1340.00),
 ('P012', '4460-A', 'Valve actuator, electric',                     'Electrical',false, 'S009',  9100.00),
 ('P013', '6210-A', 'Fuel oil transfer pump',                       'Pump',      true,  'S006', 47200.00),
 ('P014', '6220-A', 'Bronze globe valve, fuel oil',                 'Valve',     true,  'S001', 14200.00),
 ('P015', '6230-A', 'Fuel oil pipe spool',                          'Piping',    true,  'S007',  6100.00),
 ('P016', '1100-A', 'Structural steel kit, forward section',        'Structure', false, 'S010', 520000.00),
 ('P017', '2100-A', 'Main reduction gear',                          'Gearing',   false, 'S006', 410000.00),
 ('P018', '3100-A', 'Main switchboard',                             'Electrical',false, 'S009', 156000.00),
 ('P019', '5100-A', 'Mast structure, sensor',                       'Structure', false, 'S010', 238000.00),
 ('P020', '7100-A', 'Steering gear unit',                           'Gearing',   true,  'S006', 132000.00);

INSERT INTO part_equivalents VALUES
 ('EQ01', 'P001', 'P002', true, 'Engineering-declared form, fit and function equivalent');

INSERT INTO bom_items VALUES
 ('B001', 'H14-M04', 'P001', 1, 'On order',  date_add(current_date(), 5)),
 ('B002', 'H14-M04', 'P003', 1, 'In stores', date_add(current_date(), 10)),
 ('B003', 'H14-M04', 'P004', 1, 'In stores', date_add(current_date(), 10)),
 ('B004', 'H14-M04', 'P006', 2, 'In stores', date_add(current_date(), 12)),
 ('B005', 'H14-M04', 'P007', 3, 'In stores', date_add(current_date(), 12)),
 ('B006', 'H14-M04', 'P008', 1, 'In stores', date_add(current_date(), 12)),
 ('B007', 'H14-M04', 'P009', 1, 'Installed', date_sub(current_date(), 20)),
 ('B008', 'H14-M04', 'P010', 8, 'In stores', date_add(current_date(), 12)),
 ('B009', 'H14-M04', 'P011', 4, 'In stores', date_add(current_date(), 12)),
 ('B010', 'H14-M04', 'P012', 1, 'In stores', date_add(current_date(), 14)),
 ('B011', 'H14-M06', 'P005', 6, 'Installed', date_sub(current_date(), 35)),
 ('B012', 'H14-M06', 'P013', 2, 'Installed', date_sub(current_date(), 50)),
 ('B013', 'H14-M06', 'P014', 4, 'Installed', date_sub(current_date(), 40)),
 ('B014', 'H14-M06', 'P015', 2, 'In stores', date_add(current_date(), 20)),
 ('B015', 'H14-M01', 'P016', 1, 'Installed', date_sub(current_date(), 140)),
 ('B016', 'H14-M02', 'P017', 1, 'On order',  date_add(current_date(), 30)),
 ('B017', 'H14-M03', 'P018', 1, 'In stores', date_add(current_date(), 15)),
 ('B018', 'H14-M05', 'P019', 1, 'On order',  date_add(current_date(), 70)),
 ('B019', 'H14-M07', 'P020', 1, 'On order',  date_add(current_date(), 95));

-- Foundry traceability for pressure-boundary castings.
INSERT INTO part_castings VALUES
 ('C001', 'P001', 'S004', 'HL-CB-7781', 'ASTM B62 bronze', 'Verified'),
 ('C002', 'P002', 'S003', 'HL-TW-0412', 'ASTM B62 bronze', 'Cert on file, unverified'),
 ('C003', 'P003', 'S003', 'HL-TW-0409', 'ASTM B62 bronze', 'Cert on file, unverified'),
 ('C004', 'P004', 'S003', 'HL-TW-0411', 'ASTM B62 bronze', 'Cert on file, unverified'),
 ('C005', 'P005', 'S003', 'HL-TW-0398', 'ASTM B62 bronze', 'Cert on file, unverified'),
 ('C006', 'P006', 'S004', 'HL-CB-7790', 'Pump casing bronze', 'Verified'),
 ('C007', 'P013', 'S004', 'HL-CB-7794', 'Pump casing bronze', 'Verified'),
 ('C008', 'P014', 'S004', 'HL-CB-7802', 'ASTM B62 bronze', 'Verified');

INSERT INTO purchase_orders VALUES
 ('PO-9001', 'S001', 'P001', 'B001', 1, 36100.00, date_sub(current_date(), 110), date_add(current_date(), 41), 'Open - delayed', 'Foundry capacity at sub-tier supplier'),
 ('PO-9002', 'S005', 'P003', 'B002', 1, 12400.00, date_sub(current_date(), 150), date_sub(current_date(), 12), 'Received', NULL),
 ('PO-9003', 'S005', 'P004', 'B003', 1,  9800.00, date_sub(current_date(), 150), date_sub(current_date(), 10), 'Received', NULL),
 ('PO-9004', 'S006', 'P006', 'B004', 2, 88500.00, date_sub(current_date(), 200), date_sub(current_date(), 30), 'Received', NULL),
 ('PO-9005', 'S005', 'P005', 'B011', 6,  2150.00, date_sub(current_date(), 190), date_sub(current_date(), 60), 'Received', NULL),
 ('PO-9006', 'S006', 'P017', 'B016', 1, 410000.00, date_sub(current_date(), 90), date_add(current_date(), 30), 'Open - on track', NULL),
 ('PO-9007', 'S010', 'P019', 'B018', 1, 238000.00, date_sub(current_date(), 40), date_add(current_date(), 70), 'Open - on track', NULL),
 ('PO-9008', 'S006', 'P020', 'B019', 1, 132000.00, date_sub(current_date(), 30), date_add(current_date(), 95), 'Open - on track', NULL);

INSERT INTO supplier_quotes VALUES
 ('Q-4410-A', 'S001', 'P001', 36100.00, 41, date_sub(current_date(), 3), 'Current PO lead time after slip'),
 ('Q-4410-B', 'S002', 'P002', 38400.00,  9, date_sub(current_date(), 2), 'Quote submitted with ECP-2291');

INSERT INTO inventory VALUES
 ('INV01', 'P003', 'H14', 'Stores - Warehouse B', 1, 1),
 ('INV02', 'P004', 'H14', 'Stores - Warehouse B', 1, 1),
 ('INV03', 'P006', 'H14', 'Stores - Warehouse A', 2, 2),
 ('INV04', 'P007', 'H14', 'Stores - Warehouse A', 3, 3),
 ('INV05', 'P008', 'H14', 'Stores - Warehouse A', 1, 1),
 ('INV06', 'P010', 'H14', 'Stores - Warehouse C', 8, 8),
 ('INV07', 'P011', 'H14', 'Stores - Warehouse C', 4, 4),
 ('INV08', 'P012', 'H14', 'Stores - Warehouse C', 1, 1),
 ('INV09', 'P015', 'H14', 'Stores - Warehouse A', 2, 2),
 ('INV10', 'P018', 'H14', 'Stores - Warehouse A', 1, 1);

INSERT INTO work_orders VALUES
 ('WO-4401', 'H14-M04', 'Install seawater isolation valve and connect piping', 'Blocked',     date_add(current_date(), 5),  date_add(current_date(), 12), 'B001'),
 ('WO-4402', 'H14-M04', 'Install seawater cooling pumps',                      'Ready',       date_add(current_date(), 3),  date_add(current_date(), 10), NULL),
 ('WO-4403', 'H14-M04', 'Pressure test seawater loop',                         'Not started', date_add(current_date(), 13), date_add(current_date(), 17), 'B001'),
 ('WO-6401', 'H14-M06', 'Install fuel oil transfer system',                    'In progress', date_sub(current_date(), 10), date_add(current_date(), 25), NULL);

INSERT INTO supplier_alerts VALUES
 ('2026-0417', 'S003', 'Counterfeit / nonconforming material',
  'Nonconforming bronze heat lots, Tidewater Foundry',
  'Metallurgical testing found copper-alloy heat lots that do not meet ASTM B62 chemistry. Suspected counterfeit or substituted material. Parts cast from affected heat lots require independent material verification before use in pressure-boundary applications.',
  'Open', date_sub(current_date(), 26), 'Fleet Quality Assurance'),
 ('2025-0388', 'S012', 'Documentation discrepancy',
  'Certificate numbering discrepancy, Pelham Forge',
  'Mill certificate numbering did not match lot records. Corrected and verified.',
  'Closed', date_sub(current_date(), 400), 'Fleet Quality Assurance');

INSERT INTO alert_affected_lots VALUES
 ('2026-0417', 'HL-TW-0398'),
 ('2026-0417', 'HL-TW-0409'),
 ('2026-0417', 'HL-TW-0411'),
 ('2026-0417', 'HL-TW-0412');

INSERT INTO inspection_services VALUES
 ('ISV-01', 'Independent material verification (PMI and chemical analysis)', 5, 4200.00, 'Bronze pressure-boundary castings'),
 ('ISV-02', 'Radiographic inspection',                                     3, 2600.00, 'Welded and cast pressure-boundary parts');

INSERT INTO approval_authority VALUES
 ('Engineering Manager', 15000.00,  'Per-change cost impact'),
 ('Chief Engineer',      50000.00,  'Per-change cost impact'),
 ('Program Director',    250000.00, 'Per-change cost impact');

-- ---------------------------------------------------------------------------
-- 3. Sanity checks (run these after loading; expected results in comments)
-- ---------------------------------------------------------------------------

-- Row counts: hulls 3, modules 8, suppliers 13, parts 20, bom_items 19,
-- part_castings 8, purchase_orders 8, supplier_alerts 2.
-- SELECT 'hulls', COUNT(*) FROM hulls UNION ALL SELECT 'modules', COUNT(*) FROM modules
--   UNION ALL SELECT 'suppliers', COUNT(*) FROM suppliers UNION ALL SELECT 'parts', COUNT(*) FROM parts
--   UNION ALL SELECT 'bom_items', COUNT(*) FROM bom_items UNION ALL SELECT 'part_castings', COUNT(*) FROM part_castings;

-- The schedule math: original valve misses the milestone by 22 days, the
-- substitute with 5-day verification lands in 14 days vs a 19-day milestone.
-- SELECT datediff(po.expected_delivery, m.integration_milestone_date) AS days_late_vs_milestone
-- FROM purchase_orders po JOIN bom_items b ON po.bom_id = b.bom_id
-- JOIN modules m ON b.module_id = m.module_id WHERE po.po_id = 'PO-9001';          -- 22

-- The reveal: Hull 14 parts cast by the flagged foundry.
-- SELECT p.part_number, p.description, m.module_name, b.status
-- FROM part_castings c JOIN parts p ON c.part_id = p.part_id
-- JOIN bom_items b ON b.part_id = p.part_id JOIN modules m ON b.module_id = m.module_id
-- JOIN supplier_alerts a ON a.supplier_id = c.foundry_supplier_id AND a.status = 'Open'
-- WHERE m.hull_id = 'H14';   -- 3320-A, 3325-A (Module 4, In stores), 5107-C (Module 6, Installed)
