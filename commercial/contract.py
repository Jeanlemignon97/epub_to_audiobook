"""Export the contract without contacting a provider or starting the worker."""
import json
from pathlib import Path
from app.main import app

if __name__ == '__main__':
    Path('openapi.json').write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True)+'\n')
