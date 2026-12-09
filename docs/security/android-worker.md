# Android worker security baseline

MQ-004 reviewed the local smoke CLI from
[`44cdbf0`](https://github.com/nexvary/Nexvary-mq/commit/44cdbf061c531a9884a33bd50da602dd45075195).
The CLI is an operator tool. Its command line, installed SDK binaries, local
ADB server and booted stock AVD are provisioned by a trusted operator. The app,
APK content, guest observations and evidence are untrusted. See the
[runbook](../testing/android-smoke.md) for verified setup and invocation.

| Surface | Control verified in MQ-003 | MQ-004 enforcement |
| --- | --- | --- |
| Target and transport | Emulator-shaped serial on each ADB invocation and a guest emulator flag | Literal IPv4 loopback and a dedicated non-default port, read-only SDK protocol compatibility probe, exactly one ready assigned serial, pinned ADB transport ID, matching read-only AVD boot property, owner user 0, and empty forward and reverse inventories before install |
| Host credentials | Allowlisted subprocess environment, private HOME and working directory, no host shell, and no API process integration | Keep the environment boundary and use a private scratch directory under Linux `/tmp` independently of inherited temporary-directory settings |
| APK and package | Staged APK with a size cap, recorded digest, exact package/launcher check, and existing install guard | Open only a regular file via a single non-following descriptor, check for staging changes, verify the approved SHA-256 before parsing or installing, and explicitly scope package checks, install and launch to user 0 |
| Time, output and logs | Per-command time and byte bounds, bounded foreground samples and crash projection by app and launch window | Kill the local command process group on timeout or overflow. Keep raw stderr, logs and host paths out of the report |
| Evidence | Private output directory, validated PNG, restricted event fields and screenshot only after foreground checks | Require an operator-owned immediate parent with no group/other write permission and exclusively create output files. Review all files before publication |

The ADB probe uses protocol 41 as provided by the tested platform-tools
37.0.3. Client and server are checked before other ADB commands. The transport
ID prevents a serial from silently selecting a new transport during the
lifetime of that server. It is server-local and can be reused after a daemon
restart. The boot property is an identity check on the trusted provisioned
image. Android 9 exposes `ro.kernel.qemu.avd_name`. The worker also recognizes `ro.boot.qemu.avd_name` when available.

## Host-controlled prerequisites

Provision a dedicated single-run OS identity or VM with no API/provider keys,
personal home, other tests, host data mounts, or control-plane storage. Supply
SDK binaries from a trusted installation and keep job paths and all ancestor
directories under trusted control. The digest must come from an authorization
or build record independent of the untrusted file selection. A digest
identifies the artifact and does not authorize its behavior.

Bind the dedicated ADB daemon and emulator services to loopback. Restrict
other local principals and processes from reaching them. Keep exactly one
disposable AVD and keep its ADB server alive and exclusively assigned until
the run ends. Prevent new transports and forward/reverse mappings outside the
worker. ADB inventory checks are a preflight observation. Guest egress
blocking, host endpoint isolation, ADB daemon ownership, cross-run exclusion
and teardown are host controls. Disabling Android Wi-Fi and data for the
fixture does not constitute a host firewall. Reserve infrastructure checks
and production enforcement for a worker deployment with those controls.

The CLI bounds and terminates SDK subprocesses. An Android operation may have
already been accepted by the guest when a client times out. Treat that AVD
as touched and use clean state for a retry. Host roles control evidence
retention and access. Inspect screenshots and metadata for sensitive content
before publishing and retain raw private artifacts under the project's policy.

## Deterministic scenario extension

The [scenario operator CLI](../testing/android-scenarios.md) inherits this
worker's target binding, install and artifact controls. Its strict scenario
parser accepts fixed actions, validates coordinates against captured
dimensions and rejects guest shell metacharacters in text entry. Guest UI
XML is bounded and structural, and app-generated observations never supply
an SDK command. The worker only saves screenshots when the target package
is in the foreground before and after capture. Raw screenshots remain
private by default. Cancellation and deadlines stop the local subprocess
group. A separately bounded cleanup attempts force-stop and uninstall only
after verified fresh-install preconditions and an install attempt.

For deterministic scenario workers on a measured slow AVD, install,
uninstall and hierarchy read deadlines can be set at service startup within fixed caps.
The worker still enforces the scenario and step deadlines, binds every
ADB command to the authorized transport and verifies package absence
after uninstall. A failed or ambiguous cleanup blocks new work for
operator recovery. See the
[slow-emulator runbook](../testing/android-dashboard.md#rehearse-on-a-slow-authorized-emulator).
