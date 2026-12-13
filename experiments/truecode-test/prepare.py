"""Prepare a portable KDAF experiment next to a checkout of the controller."""
import argparse
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('repository', type=Path)
parser.add_argument('output', type=Path)
parser.add_argument('--provider', choices=['session', 'openai', 'ollama'], default='openai')
parser.add_argument('--model', default=None)
args = parser.parse_args()
if args.provider == 'ollama' and not args.model:
    parser.error('Supply --model for Ollama')
config = json.loads((HERE / 'experiment.json').read_text())
config['repository'] = str(args.repository.resolve(strict=True))
config['model'] = {'provider': args.provider, 'name': args.model or ('gpt-6-luna' if args.provider == 'openai' else 'codex-chat')}
args.output.mkdir(parents=True, exist_ok=False)
for step in config['steps']:
    shutil.copyfile(HERE / step['promptFile'], args.output / step['promptFile'])
    step['checks'] = [['python3', str(HERE / 'check.py'), config['repository'], '{application}', '{evidence}']]
(args.output / 'kdaf.experiment.json').write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n')
