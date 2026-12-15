# Occugate Documentation

## Overview

Occugate simulates access to occupational health data. A manager may need to verify that an employee attended an appointment. The app shows when that manager can view the attendance certificate and how the rules keep diagnoses and findings private.

Use the **App** tab to open the simulator. The bundled dataset is ready to use with fictional employees in two departments.

## Quick start

Open the hosted app at [occugate.streamlit.app](https://occugate.streamlit.app/).

### Set up locally

Get the source code from the [Occugate GitHub repository](https://github.com/so-mb/occugate).

Install Python 3.12 or later and open a terminal in the project folder. On macOS or Linux, run the following commands.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

In Windows PowerShell, create the environment with `py -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1`. Then run the same install and launch commands. Open the local URL shown in the terminal.

### Connect Mockaroo (optional)

Mockaroo is a service that generates fictional sample data. Occugate can use it to get employee names, department assignments, and certificate details for the simulator. If no API key is configured, Occugate automatically loads the demo data included with the app.

Set the `MOCKAROO_API_KEY` environment variable before launching the app, or add the following line to `.streamlit/secrets.toml` in the project folder. Keep the key and secrets file private.

```toml
MOCKAROO_API_KEY = "your-mockaroo-key"
```

## Using Occugate

### Run a scenario

1. In **Request simulator**, find **Preset scenarios**.
2. Choose **Manager requests a certificate from another department** and select **Run scenario**.

To try your own request, choose the requester, resource, employee if prompted, and purpose under **Access request**. Select **Evaluate request**.

### Read a decision

The **Decision** panel shows the request details, the result, and its reason. This preset returns **DENY** because the employee is outside the manager’s department.

![Decision panel showing a department manager's request denied because the employee belongs to another department.](occugate/docs/manager-decision.png)

_A cross-department request using the bundled demo data._

### Explore analytics

In **Analytics**, set a batch size and random seed, then select **Run batch**. Use the same dataset, size, and seed to repeat the sequence. Each batch adds to the current session’s totals. Switch between bar charts and a table to review outcomes and denial reasons.

![Analytics showing 40 simulated requests, with 2 allowed and 38 denied, alongside charts for outcomes and denial reasons.](occugate/docs/analytics.png)

_Analytics from a fresh session using bundled data, batch size 40, and seed 42._

To review individual requests, run the **Auditor reviews the session log** preset. The audit table has a CSV download option.

## How it works

The Streamlit interface creates an `AccessRequest`. The `AccessControlEngine` checks the role, resource, purpose, and relationship to the employee. The `Simulation` records the result in the audit log and returns the requested data only when access is allowed.

The following excerpt from `occugate/policy.py` implements the department check behind the denial above.

```python
if requester.role is Role.MANAGER:
    department = requester.department_code
    if (
        not department
        or not department.strip()
        or department != employee.department_code
    ):
        return _deny(
            "department_mismatch",
            "Managers may only view certificates for employees in their own department.",
        )
    scope = "department"
```

For attendance verification, the requester and employee must belong to the same organization. A department manager must also be in the employee’s department. Employers and company directors can request certificates across departments in their own organization. In every case, the employee must have a certificate marked as released before Occugate will show it.

## Data and limitations

**Using live Mockaroo data**\
A fictional sample was fetched from Mockaroo or reused from this browser’s cache.

**Using bundled demo data**\
The app uses its local JSON file if a key is missing or Mockaroo data is unavailable. The badge’s help text shows the reason.

All accounts and records used in Occugate simulations are fictional. Choose a requester to try that account’s permissions. The audit log stays with the current session. Download it as a CSV if you want to keep a copy.
