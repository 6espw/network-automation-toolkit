# Demonstration evidence

The files marked "real" come from the running Docker lab.

| File | Type | Recorded | Contents |
|---|---|---|---|
| `unit-tests-mocked.txt` | Mocked / local | 30 Nov 2026 | Final unit test output |
| `integration-tests-real.txt` | Real | 30 Nov 2026 | Final integration test output |
| `lab-isolation-real.txt` | Real | 30 Nov 2026 | Docker settings and routes inside each node |
| `report-real.html` and `.json` | Real | 30 Nov 2026 | English dashboard and its data |
| `report-real-greek.html` | Real | 30 Nov 2026 | Greek dashboard |
| `report-real-offline-device.html` | Real | 30 Nov 2026 | Dashboard with a real connection failure |
| `report-simulated.html` and `.json` | **Simulated** | 30 Nov 2026 | Dashboard made from example values |
| `demo-real.txt` | Real | 29 Nov 2026 | Output of `scripts/run_demo.sh LAB-001` |

- `demo-real.txt` is older than the display names, dashboard and final safety
  fixes. The final test results cover the current version.
- The real reports were recorded before the final Ansible and lab script fixes,
  which did not change how data is collected or how reports are made.
- In the text files, the local project path was replaced with `<project>`.
  Headings and exit codes were added when the output was saved. Nothing else
  was edited.
- No node has a default route, so it has no route outside the lab. This was
  checked by reading the routes. No test traffic was sent outside the lab.
- In the demo, exit code 3 means that `compare` found the expected change. Exit
  code 1 in the offline check is also expected.
- The `PRIVATE KEY` text in the unit test output is part of a test name. It is
  fake data, not a real key.
- The project author reviewed the dashboard in a browser. Automated screenshots
  were not possible, because Chrome crashed when it was run without a window.
