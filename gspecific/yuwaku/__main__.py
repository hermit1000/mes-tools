"""Run Yuuwaku tools against an explicitly selected workspace."""
import argparse
import importlib
import os
from pathlib import Path
import sys

COMMANDS = {'build-main': ['apply_remaining_dialogue', 'build_opening_patch'], 'validate-main': ['validate_all_dialogue'], 'build-omake': ['omake.build_patch'], 'validate-omake': ['omake.validate_patch'], 'encode-omake-images': ['omake.encode_images'], 'decode-images': ['decode_images'], 'decode-omake-images': ['omake.decode_omake_images'], 'apply-main-images': ['apply_korean_images'], 'build-font': ['build_fmtowns_font'], 'extract-omake': ['extract_omake'], 'organize-pngs': ['organize_pngs'], 'align-openings': ['align_openings'], 'align-scenarios': ['align_remaining_dialogue'], 'validate-opening-alignment': ['validate_opening_alignment'], 'prepare-load': ['prepare_load_translation'], 'analyze-flow': ['parse_control_flow'], 'probe-choices': ['probe_choices']}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=Path.cwd())
    parser.add_argument('--deploy', action='store_true', help='Copy built scripts/assets into the runtime folders')
    parser.add_argument('command', choices=COMMANDS)
    args = parser.parse_args()
    root = args.workspace.expanduser().resolve()
    if not (root/'jpn-pc98/YUWAKU').is_dir():
        parser.error('Workspace must contain jpn-pc98/YUWAKU: ' + str(root))
    if args.deploy and args.command not in ('build-main', 'build-omake'):
        parser.error('--deploy is supported only by build-main and build-omake')
    os.environ['YUWAKU_WORKSPACE'] = str(root)
    for directory in ('reverse/yuuwaku', 'reverse/yuuwaku-omake'):
        (root/directory).mkdir(parents=True, exist_ok=True)
    original_argv = sys.argv
    try:
        for module in COMMANDS[args.command]:
            sys.argv = [module] + (['--deploy'] if args.deploy else [])
            importlib.import_module('.'+module, __package__).main()
    finally:
        sys.argv = original_argv

if __name__ == '__main__':
    main()
