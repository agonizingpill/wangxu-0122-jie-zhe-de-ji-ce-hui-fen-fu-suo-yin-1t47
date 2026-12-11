CREATE TABLE changes_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    parcel_key TEXT NOT NULL CHECK(length(parcel_key) BETWEEN 1 AND 400),
reason TEXT NOT NULL CHECK(length(reason) BETWEEN 1 AND 400),
approved INTEGER NOT NULL CHECK (approved IN (0,1)),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
parcels_ref TEXT NOT NULL,
parcels_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES changes_revisions (ref, revision),
FOREIGN KEY (parcels_ref,parcels_revision) REFERENCES parcels_revisions (ref, revision)
);
CREATE INDEX changes_unwithdrawn_reference ON changes_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX changes_by_timestamp ON changes_revisions (recorded_at, ref, revision);
CREATE VIEW changes_current AS
    SELECT r.* FROM changes_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM changes_revisions AS v WHERE v.ref=r.ref
    );
