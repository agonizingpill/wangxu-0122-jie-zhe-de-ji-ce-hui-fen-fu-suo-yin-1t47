CREATE TABLE snapshots_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    change_key TEXT NOT NULL CHECK(length(change_key) BETWEEN 1 AND 400),
generation INTEGER NOT NULL CHECK (generation BETWEEN 1 AND 100000),
active INTEGER NOT NULL CHECK (active IN (0,1)),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
changes_ref TEXT NOT NULL,
changes_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES snapshots_revisions (ref, revision),
FOREIGN KEY (changes_ref,changes_revision) REFERENCES changes_revisions (ref, revision)
);
CREATE INDEX snapshots_unwithdrawn_reference ON snapshots_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX snapshots_by_timestamp ON snapshots_revisions (recorded_at, ref, revision);
CREATE VIEW snapshots_current AS
    SELECT r.* FROM snapshots_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM snapshots_revisions AS v WHERE v.ref=r.ref
    );

CREATE TABLE grid_releases (
    survey TEXT NOT NULL,
    generation INTEGER NOT NULL CHECK(generation>0),
    snapshot TEXT NOT NULL,
    snapshot_revision INTEGER NOT NULL,
    predecessor INTEGER,
    PRIMARY KEY(survey,generation),
    FOREIGN KEY(snapshot,snapshot_revision) REFERENCES snapshots_revisions(ref,revision),
    FOREIGN KEY(survey,predecessor) REFERENCES grid_releases(survey,generation)
);
CREATE TABLE grid_postings (
    survey TEXT NOT NULL,
    generation INTEGER NOT NULL,
    parcel TEXT NOT NULL,
    parcel_revision INTEGER NOT NULL,
    parcel_number TEXT NOT NULL,
    sheet TEXT NOT NULL,
    sheet_revision INTEGER NOT NULL,
    first_cell INTEGER NOT NULL,
    last_cell INTEGER NOT NULL CHECK(last_cell>=first_cell),
    PRIMARY KEY(survey,generation,parcel),
    FOREIGN KEY(survey,generation) REFERENCES grid_releases(survey,generation),
    FOREIGN KEY(parcel,parcel_revision) REFERENCES parcels_revisions(ref,revision),
    FOREIGN KEY(sheet,sheet_revision) REFERENCES sheets_revisions(ref,revision)
);
CREATE INDEX grid_overlapping_postings ON grid_postings(survey,generation,first_cell,last_cell);
CREATE TABLE active_grid_releases (
    survey TEXT PRIMARY KEY,
    generation INTEGER NOT NULL,
    FOREIGN KEY(survey,generation) REFERENCES grid_releases(survey,generation)
);
