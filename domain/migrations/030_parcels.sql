CREATE TABLE parcels_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    parcel_no TEXT NOT NULL CHECK(length(parcel_no) BETWEEN 1 AND 400),
sheet_key TEXT NOT NULL CHECK(length(sheet_key) BETWEEN 1 AND 400),
vertices INTEGER NOT NULL CHECK (vertices BETWEEN 3 AND 10000),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
sheets_ref TEXT NOT NULL,
sheets_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES parcels_revisions (ref, revision),
FOREIGN KEY (sheets_ref,sheets_revision) REFERENCES sheets_revisions (ref, revision)
);
CREATE INDEX parcels_unwithdrawn_reference ON parcels_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX parcels_by_timestamp ON parcels_revisions (recorded_at, ref, revision);
CREATE VIEW parcels_current AS
    SELECT r.* FROM parcels_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM parcels_revisions AS v WHERE v.ref=r.ref
    );
