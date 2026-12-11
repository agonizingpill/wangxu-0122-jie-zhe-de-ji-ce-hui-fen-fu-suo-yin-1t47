CREATE TABLE surveys_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    region TEXT NOT NULL CHECK(length(region) BETWEEN 1 AND 400),
scale INTEGER NOT NULL CHECK (scale BETWEEN 100 AND 100000),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES surveys_revisions (ref, revision)
);
CREATE INDEX surveys_unwithdrawn_reference ON surveys_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX surveys_by_timestamp ON surveys_revisions (recorded_at, ref, revision);
CREATE VIEW surveys_current AS
    SELECT r.* FROM surveys_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM surveys_revisions AS v WHERE v.ref=r.ref
    );
