"""Admission for the single fixed Firecracker shape. Never authorizes dispatch."""
import re


DEFAULT = object()  # Omitted by legacy callers. An explicit null is invalid.


def admit(image, requirements=DEFAULT):
    """Accept only profiles fully represented by the existing image-bound queue."""
    if type(image) is not str or not re.fullmatch("[a-f0-9]{64}", image):
        raise ValueError("invalid image digest")
    if requirements is not DEFAULT:
        check_shape(requirements)


def check_shape(requirements):
    shape = dict(guest_os="linux", arch="x86_64", vcpus=2, memory_mib=4096, gpus=0)
    if type(requirements) is not dict or requirements.keys() != shape.keys():
        raise ValueError("missing or unknown capability")
    for field, expected in shape.items():
        value = requirements[field]
        if type(value) is not type(expected) or value != expected:
            raise ValueError(f"unsupported capability: {field}")


def capacity_ok(cores, mib):
    return (type(cores) is int and 16 <= cores < 2**63
            and type(mib) is int and 120 * 1024 <= mib < 2**63)


def check_host(report):
    """Supplement the signed hardware checks. Physical GPUs confer no entitlement."""
    if type(report) is not dict or type(report.get("checks")) is not dict:
        raise ValueError("invalid host report")
    if not capacity_ok(report.get("available_cpus"), report.get("memory_mib")):
        raise ValueError("invalid capacity")
    if report.get("os", "linux") != "linux" or report.get("arch", "x86_64") != "x86_64":
        raise PermissionError("incompatible host")
    if {"guest_os", "vcpus", "gpus", "gpu", "gpu_enabled"} & report.keys():
        raise ValueError("guest settings belong in capabilities")
    count = report.get("physical_gpus", 0)
    if type(count) is not int or count < 0:
        raise ValueError("invalid physical GPU inventory")
    if "capabilities" in report:
        check_shape(report["capabilities"])
