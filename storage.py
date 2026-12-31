"""Saves cases to a private GitHub repo when secrets are set, otherwise to a file on this computer."""
import base64
import io
from pathlib import Path

import pandas as pd
import requests

COLUMNS = ["case_id", "date", "species", "age", "weight_kg", "tag_or_village", "temp_f", "signs",
           "app_top_3", "final_diagnosis", "confirmed_by", "treatment_given", "outcome", "notes"]
LOCAL_FILE = Path(__file__).parent / "cases.csv"
FILE_IN_REPO = "cases.csv"


class SaveError(Exception):
    pass


def _read_csv(raw: str) -> pd.DataFrame:
    if not raw.strip():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(io.StringIO(raw), dtype=str, keep_default_na=False).reindex(columns=COLUMNS, fill_value="")


class LocalStore:
    is_permanent = False

    def load(self):
        return _read_csv(LOCAL_FILE.read_text(encoding="utf-8")) if LOCAL_FILE.exists() else _read_csv("")

    def change(self, edit):
        frame = edit(self.load())
        frame.to_csv(LOCAL_FILE, index=False, encoding="utf-8")
        return frame


class GitHubStore:
    is_permanent = True

    def __init__(self, token, repo, branch="main"):
        self.repo_url = f"https://api.github.com/repos/{repo}"
        self.url = f"https://api.github.com/repos/{repo}/contents/{FILE_IN_REPO}"
        self.branch = branch
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}

    def _refuse_public_repo(self):
        """Case records hold tag numbers and villages, so they must never go to a public repo."""
        try:
            r = requests.get(self.repo_url, headers=self.headers, timeout=20)
        except requests.RequestException as err:
            raise SaveError("Could not reach GitHub. Check the internet connection.") from err
        if r.status_code != 200:
            raise SaveError(f"GitHub could not open the cases repo (code {r.status_code}). Check the token and name.")
        if r.json().get("private") is not True:
            raise SaveError("Not saved: the cases repo is public. Use a private repo.")

    def _get(self):
        try:
            r = requests.get(self.url, headers=self.headers, params={"ref": self.branch}, timeout=20)
        except requests.RequestException as err:
            raise SaveError("Could not reach GitHub. Check the internet connection.") from err
        if r.status_code == 404:
            return _read_csv(""), None
        if r.status_code != 200:
            raise SaveError(f"GitHub refused to read the cases (code {r.status_code}). Check the token.")
        body = r.json()
        return _read_csv(base64.b64decode(body["content"]).decode("utf-8")), body["sha"]

    def load(self):
        return self._get()[0]

    def change(self, edit):
        """Read the newest file, apply the edit, write it back. Tries again if someone saved in between."""
        self._refuse_public_repo()
        for _ in range(3):
            frame, sha = self._get()
            frame = edit(frame)
            body = {"message": "Update cases", "branch": self.branch,
                    "content": base64.b64encode(frame.to_csv(index=False).encode("utf-8")).decode()}
            if sha:
                body["sha"] = sha
            try:
                r = requests.put(self.url, headers=self.headers, json=body, timeout=20)
            except requests.RequestException as err:
                raise SaveError("Could not reach GitHub, so the case may not be saved. Check Saved cases.") from err
            if r.status_code in (200, 201):
                return frame
            if r.status_code == 404:
                raise SaveError(f'GitHub did not accept the save. Check the token, the repo name and that the '
                                f'branch "{self.branch}" exists.')
            if r.status_code not in (409, 422):
                raise SaveError(f"GitHub refused the save (code {r.status_code}). Check the token.")
        raise SaveError("The save clashed with another save. Please try again.")


def add_case(store, case):
    def edit(frame):
        if case["case_id"] in set(frame["case_id"]):   # a repeated tap must not save twice
            return frame
        row = pd.DataFrame([{c: str(case.get(c) or "") for c in COLUMNS}])
        return pd.concat([frame, row], ignore_index=True)
    return store.change(edit)


def update_case(store, case_id, values):
    def edit(frame):
        if case_id not in set(frame["case_id"]):
            raise SaveError("That case is no longer in the file.")
        for key, value in values.items():
            frame.loc[frame["case_id"] == case_id, key] = str(value or "")
        return frame
    return store.change(edit)
