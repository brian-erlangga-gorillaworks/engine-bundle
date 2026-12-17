# Engine regression checklist

Run `python -B scripts/check_capabilities.py --run` from the bundle root. The default command checks discovery only. CI runs the entire Python suite with both YAML loaders and checks that each named regression actually passed. Browser and Studio board tests run in the UI job. See [the branch audit](regression-audit.md) for scope.

When replacing an implementation, keep the behavior and update the test reference if its name changes. Retiring a capability requires an explicit change to the baseline in the checker and a reason in the audit. New protections need a failure case that would have caught the original problem.

| Key | Required behavior | Regression in scripts/tests |
|---|---|---|
| handoff | Read only the requested local project brief | `test_chat_preview.PreviewTest.test_handoff_is_explicit_scoped_and_only_reads_brief` |
| routing | Resolve model and effort before setup | `test_chat_preview.PreviewTest.test_action_models_are_available_before_project_setup` |
| interview | Preserve proportional product interviews and explicit draft approval | `test_interview.InterviewTest.test_interactive_interview_has_followups_and_explicit_scope_gate` |
| spec_hold | Return the material decision from headless discovery without changing approved artifacts | `test_interview.InterviewTest.test_codex_spec_preserves_baseline_and_stores_owner_question` |
| discovery | Hold ambiguous overwrites and missing user journeys | `test_parallel.BatchTests.test_discovery_rejects_assumed_overwrite_and_lost_scope` |
| traceability | Find existing specs from plain English | `test_context.ContextTests.test_existing_docs_and_plain_english` |
| drift | Invalidate proof when approved inputs change | `test_context.ContextTests.test_plan_scope_and_all_bound_sources_invalidate_proof` |
| budget | Reject paused work before spending sessions | `test_ship.ShipTest.test_codex_stopped_or_strict_build_never_reserves_a_session` |
| queue | Respect blockers, slots and overlapping paths | `test_queue.QueueTest.test_collisions_unknown_paths_and_unplanned_agent` |
| ticket_cut | Compare safe overlap, serial work, combined ownership and coordination costs while retaining every check | `test_cut.CutTests.test_effective_width_and_cost` |
| ticket_recut | Reuse approved sources on rerun, derive separate checks and preserve the final integration gate | `test_recut.RecutTests.test_rerun_derives_independent_work_and_preserves_integration` |
| worktree | Preserve active, locked and busy checkouts | `test_gwstack.SprintFlowTest.test_prune_protects_running_and_locked_checkouts` |
| parallel | Combine independent workers before one sweep and review | `test_parallel.BatchTests.test_concurrent_workers_then_one_sweep_and_review` |
| patch | Bind integrated changes to worker file contents | `test_parallel.BatchTests.test_combined_patch_matches_worker_blobs` |
| limit | Enforce the project limit on the combined commit | `test_parallel.BatchTests.test_combined_commit_obeys_project_limit` |
| tree | Check the committed tree and parent | `test_parallel.BatchTests.test_commit_must_preserve_the_checked_tree` |
| pause | Stop paused integrations after fetch | `test_parallel.BatchTests.test_pause_during_local_fetch_prevents_feature_update` |
| isolation | Prevent unrelated changes from entering a commit | `test_ship.ShipTest.test_codex_never_commits_unrelated_changes` |
| repair | Allow progress through a fourth review | `test_ship.ShipTest.test_repair_extended_progress_and_fourth_review` |
| escalation | Retry recurring evidence once with a fresh builder | `test_ship.ShipTest.test_codex_repeated_finding_gets_one_fresh_builder_then_full_verification` |
| resume | Keep escalation state through a budget pause and park persistent defects | `test_ship.ShipTest.test_codex_escalation_survives_budget_pause_then_parks_on_third_failure` |
| review | Keep reviewer input independent of the builder report | `test_fresh_reviewer.FreshReviewerTest.test_fresh_restricted_query_sees_the_diff_and_no_builder_report` |
| proof | Require executable acceptance even with a green report | `test_ship.ShipTest.test_green_claim_cannot_replace_failing_golden_command` |
| controls | Require the intended negative control to fail | `test_proof.ProofTest.test_only_intended_failure_is_a_negative_control` |
| skips | Reject skipped, retried or empty browser evidence | `test_proof.ProofTest.test_playwright_rejects_skips_empty_expected_failures_and_retries` |
| prevention | Reject vacuous regression checks | `test_correct.CorrectTest.test_rule_runs_on_new_checkout_and_vacuous_driver_fails` |
| hill_signal | Reject noisy gains, regressions and hard limit breaches | `test_hillclimb.Scoring.test_training_gain_noise_and_guard_cannot_mask_regressions` |
| hill_scope | Keep experimental pipeline evidence isolated from approved answers and baselines | `test_hillclimb.Scoring.test_pipeline_trial_preserves_answers_and_detects_leakage` |
| pipeline | Detect a field regression against the saved baseline | `test_pipeline_eval.EvalTest.test_passes_then_baseline_then_catches_regression` |
| risk | Hold high-risk paths and oversized changes for a human | `test_review.ClassifyTest.test_risky_paths_size_and_ai` |
| human | Require one current independent approval on risky work | `test_shadow.Decisions.test_risky_needs_one_current_independent_vote` |
| shadow | Keep offline decisions read-only | `test_shadow.Checkout.test_runner_offline_repeat_no_side_effects` |
| workflow | Reject stale attempts, changed code and partial jobs | `test_pr_ci.Workflow.test_stale_attempt_moved_code_and_incomplete_or_ambiguous_jobs` |
| ready | Block ambiguous or moving Ready evidence | `test_pr_ci.Workflow.test_ambiguous_and_moving_ready` |
| merge | Verify a PR before merging the pinned change | `test_delivery.Verification.test_real_commands_then_fresh_review_then_pinned_merge` |
| parent | Hold changed CI and refuse to confirm an unexpected squash parent | `test_delivery.Adapters.test_ci_drift_and_wrong_squash_parent_never_confirm` |
| legacy | Block direct merges from a supplied verdict | `test_review.MergeCliTest.test_legacy_merge_cannot_bypass_receipts` |
| automatic | Require opt-in and prevent blind retries | `test_autodelivery.AutomaticDelivery.test_explicit_opt_in_and_no_blind_retry` |
| selection | Stop if Ready changes during selection | `test_autodelivery.AutomaticDelivery.test_ready_transition_during_selection_holds_the_action` |
| tracker | Require proof for completion labels | `test_watch.WatchTest.test_no_done_label_for_a_clean_verdict_without_fresh_proof` |
| linear | Move only the intended active issue state | `test_delivery.Adapters.test_move_only_exact_active_state` |
| outcomes | Track regressions per merge risk tier | `test_review.OutcomeTest.test_stats_and_advice` |
| gallery | Expose only indexed local captures | `test_gallery.GalleryTest.test_embeds_only_indexed_captures_once_and_escapes_html` |
| studio | Require review evidence before showing saved loops | `test_studio_loops.StudioLoopsTest.test_sparse_flight_rows_do_not_create_review_loops` |
| dashboard | Preserve current and recent worktrees in the source view | `test_studio_source.SourceDeskTest.test_active_worktrees_keeps_this_checkout_and_the_newest` |
| usage | Avoid counting cached tokens twice | `test_usage.UsageTest.test_phases_are_additive_and_cache_is_included_once` |
| evals | Detect an engine score regression | `test_evals.EvalsTest.test_compare_flags_regressions` |
| idle | Give active sessions time within a hard limit | `test_monitor.MonitorTest.test_productive_session_gets_time_but_never_exceeds_hard_cap` |
| accounting | Never add cumulative usage to turn totals | `test_monitor.MonitorTest.test_turn_and_cumulative_snapshots_do_not_stack` |
| checkpoint | Preserve uncertain edits without automatic commits | `test_recovery.RecoveryTest.test_unsafe_edits_untouched` |
| recovery | Require another builder, sweep and fresh review after interruption | `test_parallel.BatchTests.test_timeout_checkpoint_requires_another_builder_and_both_gates` |
| retry | Limit timeout recovery to one retry | `test_parallel.BatchTests.test_repeated_timeout_stops_after_one_retry` |
| prevention_first | Prove a first-occurrence regression fails and its fix passes | `test_correct.CorrectTest.test_first_finding_requires_broken_and_current_checks` |
| pending_repair | Keep incomplete prevention work eligible for recovery only | `test_recovery.RecoveryTest.test_pending_rule_allows_checkpoint_but_never_approval` |
| sweep_prevention | An interrupted sweep still requires coverage for its recorded cases | `test_ship.ShipTest.test_first_policy_keeps_timed_out_findings_until_a_real_check_exists` |
| trial | Require all seven commands in the live repair trial | `test_recovery.RecoveryTest.test_resilience_trial_contract` |
| adaptive | Spend the reserve only after independent checks prove earlier repairs | `test_adaptive.AdaptiveTest.test_new_findings_release_only_enough_for_full_cycle` |
| reserve | Hold on stale, missing or failed evidence, repeated defects and hard limits | `test_adaptive.AdaptiveTest.test_exact_controls_and_fresh_head_required` |
| hours | Identify exhausted agent hours without resetting the ledger | `test_chat_preview.PreviewTest.test_hours_exhausted_explains_hold_without_resetting_it` |
| precheck | A clean model report cannot override failed host verification | `test_adaptive.AdaptiveTest.test_red_proof_never_reaches_review_as_a_cached_success` |
| qualification | Require paired evidence before the trial can pass | `test_focused.FocusedTest.test_trial_requires_complete_paired_evidence` |
| recurrence | Escalate recurring rules across tickets and preserve full verification after stronger repairs | `test_focused.FocusedTest.test_rule_recurrence_routes_stronger_and_only_proven_variants_extend` |
| variant | Hold repeated variants without fresh evidence of progress | `test_focused.FocusedTest.test_new_variant_requires_fresh_independent_proof` |
| legacy_rule | Recognize changed action targets across old reports and budget pauses | `test_focused.FocusedTest.test_legacy_titles_and_new_ids_share_rule_across_resume` |
| focused | Stop a failed repair before paid exploration and run all checks after the next fix | `test_focused.FocusedTest.test_red_repair_skips_exploration_then_verifies_everything` |
| triage | Hold contradictory requirements even after passing checks | `test_focused.FocusedTest.test_conflict_stops_even_on_green` |
| scope | Require independent review of out-of-scope suggestions | `test_focused.FocusedTest.test_suggestion_receives_independent_review` |
| trial_log | Preserve recognized Windows browser shutdown logs without accepting dirty inputs | `test_adaptive.AdaptiveTest.test_trial_preserves_only_new_chromium_shutdown_logs_during_verification` |
| gpu_log | Preserve isolated Windows trial diagnostics without ignoring unrelated changes | `test_adaptive.AdaptiveTest.test_trial_gpu_diagnostics_preserved_and_other_edits_still_block` |
| eligibility | Reject unsupported eligibility and propose only | `test_ticket.TicketTest.test_proposal_never_grants_readiness` |
| recheck | Recheck the current issue and its actual blockers at each pickup | `test_ticket.TicketTest.test_recheck_each_time` |
| approval | Hold missing human approval or changed scope | `test_ticket.TicketTest.test_human_and_approved_context_required` |
| aliases | Route without department labels while respecting legacy holds | `test_queue.QueueTest.test_optional_routes_and_human_holds` |
| triggers | Keep single-ticket readiness separate from feature dispatch | `test_watch.WatchTest.test_one_ticket_is_never_a_feature_trigger` |
| owner_flow | Protect configured prototype issues from automatic promotion and closure | `test_delivery.Adapters.test_owner_flow_cannot_be_completed_by_delivery` |
| approved_run | Refresh and claim independent work inside a trusted run | `test_ready.ReadyTest.test_adapter_progress_without_batch_barrier` |
| human_resume | Never silently clear a human hold | `test_ready.ReadyTest.test_holds_are_sticky_across_refreshes` |
| human_merge | Require a verified human merge on the current revision | `test_ready.ReadyTest.test_critical_merge_and_changed_pr` |
| critical | Block payment merges after a green human vote | `test_shadow.Decisions.test_payments_require_actual_human_merge` |
| trigger | Preserve distinct prevention controls when a display ID repeats | `test_focused.FocusedTest.test_display_id_reuse_preserves_distinct_controls` |
| chatgpt | Require ChatGPT login for each Codex session | `test_codex.CodexTest.test_login_is_checked_before_each_call` |
| arc_inspection | A paused Arc inspection cannot dispatch a feature | `test_worker.Worker.test_arc_inspection_is_not_approval` |
| sandbox_preflight | Refuse sandbox setup failures before model launch | `test_worker.Worker.test_sandbox_rejects_loopback_before_model` |
| feature_dispatch | Require fresh sweep and independent review after a worker repair | `test_worker.Worker.test_feature_worker_repair_and_exact_review` |
| feature_revoke | Withdraw approval before final QA | `test_worker.Worker.test_revocation_after_review_never_goes_green` |
| builder_hold | Preserve owner questions and the checkout warning without committing or starting QA | `test_builder_holds.BuilderHoldTest.test_owner_question_survives_dirty_checkout` |
| browser_size | Count product lines consistently at commit and review while retaining strict path checks | `test_builder_holds.BuilderHoldTest.test_browser_regression_count_at_commit_and_review` |
| feature_proof | Stop when an approved check driver changes | `test_worker.Worker.test_modified_acceptance_driver_stops_before_sweep` |
| linear_hold | Preserve a blocked build and its reason without claiming QA | `test_progress.Linear.test_failed_build_stays_open_with_reason` |
| linear_progress | Follow real commits and repair rounds without closing local work | `test_progress.Linear.test_repair_and_review_do_not_close_unpublished_work` |
| linear_completion | Require published evidence before closing issues and parent stories | `test_progress.Linear.test_published_proof_closes_one_issue_then_parent` |
| linear_ack | Stop on lost acknowledgment without duplicate tracker writes | `test_progress.Linear.test_ambiguous_write_never_retried` |
| desk_pickup | Dispatch one assigned candidate and require verification | `test_desk_bridge.Bridge.test_single_candidate_not_a_loop` |
| desk_hold | Keep uncertain claims reserved | `test_desk_bridge.Bridge.test_ambiguous_or_blocked_claim_retained` |
| desk_scope | Prevent out-of-scope ticket commits | `test_desk_bridge.Bridge.test_scope_violation_never_commits` |
| capacity | Check the plan fits the budget before launching | `test_ship.ShipTest.test_no_spend_when_focused_plan_cannot_fit` |
| preflight | Hold a paused worker or missing acceptance checks | `test_ship.ShipTest.test_check_refuses_invalid_acceptance_and_pause` |
| login_policy | Require fresh operator verification of account hard stops | `test_subscription.Subscription.test_plan_receipt_required_on_each_worker` |
| worker_models | Pass exact model and effort with CLI limits | `test_subscription.Subscription.test_native_model_and_limits_no_fallback` |
| no_fallback | Refuse alternate auth routes before launch | `test_subscription.Subscription.test_no_credential_or_backend_switch` |
