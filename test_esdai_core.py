import esdai_core as core


TEST_NAMES = [
    "test_fingerprint_determinism",
    "test_path_and_relations",
    "test_directional_links",
    "test_status_is_derived_from_all_experiments",
    "test_status_refuted_only",
    "test_experiment_rejects_both_flags",
    "test_experiment_provenance_recorded",
    "test_experiment_input_types",
    "test_unsupported_values_rejected",
    "test_nested_values_normalized",
    "test_timestamp_requires_timezone_and_is_utc",
    "test_experiment_ids_and_timestamps",
    "test_nested_mutation_isolated",
    "test_global_experiment_id_uniqueness",
    "test_read_only_views",
    "test_concept_identity_protected",
    "test_concept_kind_changes_only_through_network",
    "test_experiments_remain_mutable_through_api",
    "test_fingerprint_collision_refused",
    "test_link_is_atomic_on_failure",
    "test_conflicting_inverse_rejected",
    "test_directed_and_undirected",
    "test_self_link_rejected",
    "test_invalid_inputs",
    "test_discover_unknown_concepts",
    "test_discover_dedupes_duplicates",
    "test_kind_conflict_refused",
    "test_discover_combinations_novelty",
    "test_discover_limit",
    "test_serialize_roundtrip",
    "test_verify_consistency_structured",
    "test_verify_consistency_orphan_and_missing_entries",
    "test_aliases_not_stored_for_spelling_variants",
    "test_aliases_rejected_in_schema_v1",
    "test_typo_raises_by_default",
    "test_from_dict_rejects_fingerprint_mismatch",
    "test_from_dict_rejects_unknown_edge_target",
    "test_from_dict_rejects_missing_links_entry",
    "test_from_dict_rejects_orphan_links_entry",
    "test_empty_links_entries_roundtrip",
    "test_from_dict_rejects_duplicate_edges",
    "test_from_dict_rejects_malformed_experiment",
    "test_from_dict_rejects_schema_problems",
    "test_from_dict_rejects_bad_fingerprint_key",
    "test_from_dict_rejects_verified_outcome_mismatch",
    "test_from_dict_rejects_undefined_relation_and_bad_inverse",
]


def _make_test(test_function):
    def wrapper():
        test_function()

    wrapper.__name__ = test_function.__name__
    wrapper.__doc__ = test_function.__doc__
    return wrapper


for test_name in TEST_NAMES:
    globals()[test_name] = _make_test(getattr(core, test_name))