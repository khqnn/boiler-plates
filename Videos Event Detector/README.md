# Camera Video Person Filter

Scan a folder of camera videos, keep only the ones with people in them,
and extract short clips around every detected event. Runs on Apple Silicon
(M2/M3) with the MPS GPU backend.

---

## Quick start

```bash
git clone <your-repo-url>
cd person_detection
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python detect_events.py -i ./vids -o ./filtered_people