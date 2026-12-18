"""Register a human-reviewed Notes snapshot against its final receipt. Local operator only."""
import argparse
from pathlib import Path

from desk_qa_preview import register


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--run',required=True)
    parser.add_argument('--reviewed-inventory-sha256',required=True)
    args=parser.parse_args()
    db=Path.home()/'.gwstack-runner'/'desk'/'pilot.db'
    if not db.is_file():
        parser.error('Local Notes dashboard database unavailable')
    register(db,args.run,args.source,args.reviewed_inventory_sha256)
    print('Registered the reviewed Notes preview for this result.')
