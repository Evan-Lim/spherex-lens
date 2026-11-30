"""Upload the SPHEREx-Lens subjects to YOUR Zooniverse project (run this yourself).
  pip install panoptes-client
  python upload_subjects.py --project-id 12345 --subject-set "SPHEREx-Lens pilot 1"
Asks for your Zooniverse username/password interactively (getpass); nothing is saved to disk.
Only the image and an anonymous #subject_id are uploaded; the answer key stays in key_private.csv."""
import argparse, csv, getpass, os
from panoptes_client import Panoptes, Project, Subject, SubjectSet

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--project-id", required=True); ap.add_argument("--subject-set", required=True)
    ap.add_argument("--limit", type=int, default=0, help="upload only the first N (for a test run)")
    a = ap.parse_args()
    Panoptes.connect(username=input("Zooniverse username: "), password=getpass.getpass("Zooniverse password: "))
    project = Project.find(a.project_id)
    ss = SubjectSet(); ss.links.project = project; ss.display_name = a.subject_set; ss.save()
    rows = list(csv.DictReader(open(os.path.join(HERE, "manifest.csv"))))
    if a.limit: rows = rows[:a.limit]
    subjects = []
    for r in rows:
        s = Subject(); s.links.project = project
        s.add_location(os.path.join(HERE, "subjects", r["image"]))
        s.metadata.update({"#subject_id": r["#subject_id"]})
        s.save(); subjects.append(s)
        if len(subjects) % 50 == 0: print(len(subjects), "uploaded", flush=True)
    ss.add(subjects)
    print(f"done: {len(subjects)} subjects in subject set '{a.subject_set}' (id {ss.id}). Link it to your workflow in the Project Builder.")


if __name__ == "__main__":
    main()
