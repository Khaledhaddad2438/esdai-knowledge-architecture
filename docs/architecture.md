
# ESDAI Architecture

## 1. Concept Identity

Each concept is represented by a normalized digital fingerprint.

The current implementation uses Unicode NFKC normalization,
case folding, whitespace trimming, and a truncated SHA-256 hash.

## 2. Knowledge Relationships

Concepts are connected through explicitly defined relationships.

The architecture supports directed relationships with inverse
relations, as well as undirected relationships.

## 3. Experimental Evidence

Experiments are associated with concepts and contain:

- Unique experiment identifiers
- Timezone-aware timestamps
- Experimental conditions
- Recorded results
- Outcomes
- Sources and methods
- Uncertainty descriptions

## 4. Evidence-Based Status

Concept status is derived from recorded experiment outcomes:

- Hypothesis
- Verified
- Refuted
- Contested

These labels represent recorded evidence classifications.
They do not constitute independent scientific proof.

## 5. Candidate Combination Discovery

The prototype identifies combinations of concepts that are
not connected within a specified graph depth.

These combinations are candidates for further investigation,
not automatically validated discoveries.

## 6. Consistency Verification

The architecture checks structural integrity, including:

- Fingerprint consistency
- Relationship inverse symmetry
- Reverse-edge existence
- Experiment identifier uniqueness
- Missing and orphaned link entries

## 7. Current Limitations

The current prototype does not independently validate
scientific claims, implement semantic understanding,
or establish causal relationships from data.

These are research and development directions.

---

Khaled Elhaddad
Founder & Architecture Designer
Gaza, Palestine
