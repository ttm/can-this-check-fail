# Can this check fail?

A green check means one of two things: the software is right, or the check cannot see what is wrong. This small tool tells them apart. It keeps a known fault beside a check, plants the fault in a copy of the code, and expects the check to fail for the stated reason.

It is one Python file with no dependencies, and it works with any check that starts from a command line. This is a first version, built around one real example.

## A real example: HeuDiConv

[HeuDiConv](https://github.com/nipy/heudiconv) organizes brain scans. In [pull request 877](https://github.com/nipy/heudiconv/pull/877) Claude Code wrote a timezone fix and its tests, and the description reports that 6 test cases fail when the old code is put back. That proof was seen once and lives in the text of the pull request. Here it is as two files that anyone can run again:

| Fault: the old code is back | Cases that fail |
|---|---|
| [The time in the JSON file is read without the timezone of the scan](examples/heudiconv/sidecar-time-without-timezone.patch) | 5 |
| [The timezone is not among the DICOM tags that are read](examples/heudiconv/timezone-tag-not-read.patch) | 1 |

Both faults are still caught in [HeuDiConv as of 3 December 2026](https://github.com/nipy/heudiconv/tree/d620d326f59a723c2ab5b57de76f6060fc4e2345).

Keeping the proof took some care. After that pull request, the lines around one fault changed and one of the two tests [got a new name](https://github.com/nipy/heudiconv/commit/6144066). The [controls written for the first version](examples/heudiconv/as-in-877) no longer fit, and the tool says so:

```
could not run: sidecar-time-without-timezone
    renew this control, its fault no longer fits: error: heudiconv/bids.py: patch does not apply
could not run: timezone-tag-not-read
    the check does not pass without the fault: ERROR: not found: heudiconv/tests/test_dicoms.py::test_get_acquisition_timestamps
0 of 2 faults caught for the stated reason
```

## Write a control

A control is a text file beside a patch. [This one](examples/heudiconv/timezone-tag-not-read.control) is from the example:

```
# The timezone is not among the DICOM tags that are read, so the scan times come out without it.
check:  python -m pytest heudiconv/tests/test_dicoms.py::test_get_file_timings_times
fault:  timezone-tag-not-read.patch
reason: FAILED heudiconv/tests/test_dicoms.py::test_get_file_timings_times[+0100]
reason: 1 failed
origin: https://github.com/nipy/heudiconv/pull/877
```

* `check` is the command, run from the top folder of the project.
* `fault` is a patch that breaks the code. A bug you already fixed is a good choice: `git diff FIXED BEFORE -- path/to/the/code > old-bug.patch`.
* `reason` is text that the failing check must print. With several lines, each must appear.
* `origin` says where the fault comes from: a past bug, a requirement or an invention.

Then, with Python 3.10 or newer and Git:

```sh
python controls.py path/to/project path/to/*.control
```

| Result | Meaning |
|---|---|
| caught | The check passes on the clean copy, and fails on the faulty one for the stated reason |
| failed for another reason | It fails on the faulty copy, but the stated text is not there |
| missed | It passes with the fault in place |
| could not run | The check fails without the fault, the stated text appears without it, or the patch no longer fits |

Only the first counts as proof. The exit status is 0 when every fault is caught, 1 when one is not, and 2 when a control cannot be read.

The tool works on temporary copies, without the `.git` folder, and leaves the project as it was. It runs the command in the control and the code in the project, so use it with projects and controls you trust.

## The tool is checked the same way

Its [own controls](own) plant three faults in `controls.py`. On the first run, one was missed: a test that looked right could not fail, because its patch lacked the header that `git diff` writes. Now all three are caught.

```sh
python3 test_controls.py
python3 controls.py . own/*.control
```

## Repeat the HeuDiConv example

Use a separate environment. HeuDiConv brings the small sample files that these tests read.

```sh
git clone https://github.com/nipy/heudiconv && git -C heudiconv checkout d620d326f59a723c2ab5b57de76f6060fc4e2345
echo '__version__ = "0+source"' > heudiconv/heudiconv/_version.py
python -m pip install -r examples/heudiconv/requirements.txt
python controls.py heudiconv examples/heudiconv/*.control
```

## License

[Apache 2.0](LICENSE). The patches in `examples/heudiconv` contain lines from HeuDiConv, copyright its developers, under the same license. HeuDiConv is a separate project.
