# R030 guardian implementation readiness at 5bbff5523933844d739aadb63be3e63512e040c7

## Blocker — package construction fails for all modes

In distribution/manage.py lines 36–47 and 57, REQUIRED includes lab/guardian.py while GROUPS["lab"] omits it. The validate() inequality at line 116 is unsatisfiable. Both building and validating releases fail before the signed launcher can exercise the guardian.

Run python -B -c "from distribution import manage as m; print(m.REQUIRED-m.ALLOWED); m.validate(m.tracked())". Observed {'lab/guardian.py'} and ValueError "Missing or unexpected package member". Adding lab/guardian.py and lab/test_guardian.py to ALLOWED in an isolated Python process produced a 262-member, 2,572,388-byte in-memory ZIP without editing the checkout. Add both to GROUPS["lab"], assert REQUIRED <= ALLOWED and rerun signed package setup and maintenance tests.

## Recovery scope and evidence

- Read control/microvm.py (fenced, recover, worker, drive), lab/guardian.py (_claim, _frames, _drain, supervise), lab/cell.py and lab/scope.py. Scope and secret commit together before boot. Missing or invalid evidence after binding keeps the hold in quarantine, including after a host reboot. An unbound launch can be released only while STARTING without lease or sample. The authenticated tag is local to the trusted UID and controller. It cannot establish independent privileged authority or guest identity.
- distribution/manage.py lines 233–240 requires a terminal stop sample and matching settlement entry for each VM. A recovered fenced-waiver has neither, so the crash sequence from control/test_microvm.py lines 61–94 followed by drain and backup, upgrade or uninstall requires manual reconciliation as documented in distribution/README.md line 37. Preserve that refusal and document a supported reconciliation procedure before promising automatic maintenance after crashes.
- Ubuntu WSL env -u VANDER_CELL_ASSETS python3 -B -m unittest -v lab.test_guardian passed five tests covering stale identity and duplicate claim, receipt validation, partial EOF, populated scope refusal and directory checks. One live KVM case skipped by design. No live VM, PostgreSQL or signature ceremony performed in this review. No repository edits.

## Remediation retest at a0c3e54fde9ac27bba8ea8579271b903f0f63d54

The package blocker is closed. With no staged differences, manage.tracked() read the working clone index, REQUIRED minus ALLOWED was empty and manage.validate() passed. The rebuilt in-memory ZIP contained 262 entries and 2,572,585 bytes. ZIP CRC checks passed and both lab/guardian.py and lab/test_guardian.py matched their indexed contents. SHA-256 394bfd3b04fe2250a703d404b4209994d6f0f90e777be133f552417fa5f0a639 matches the signed run in g30b.log. All seven distribution.test_release tests passed on Ubuntu WSL, including test_required_members_are_packaged.

The supplied g30b.log reports Journey.test_guest passed, 15 samples, 16 net micro-units, three terminated boxes and successful restore, signed return and removal. The compatible predecessor differs only in web/style.css (distribution/accept_vm.py, exercise). This evidence covers a compatible update and does not establish historical V6 VM upgrade coverage. No additional blocker found for the tested local scope. Manual waiver reconciliation and independent authority limitations above still apply. Retest used no live VMs or PostgreSQL.
