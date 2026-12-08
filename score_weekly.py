"""Score verified weekly CSV using frozen BG/BB parameters; pymc-marketing backend."""
import argparse
import csv
import json
from weekly_data import score_csv

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('csv')
    parser.add_argument('--parameters',required=True)
    parser.add_argument('--output',default='weekly_predictions.json')
    args=parser.parse_args()
    with open(args.parameters,encoding='utf-8') as stream:
        artifact=json.load(stream)
    try:
        with open(args.csv,encoding='utf-8-sig',newline='') as stream:
            results=score_csv(stream,artifact)
    except (ValueError,csv.Error) as error:
        parser.error(str(error))
    with open(args.output,'w',encoding='utf-8') as stream:
        json.dump(results,stream,ensure_ascii=False,indent=2)
    print(f'Profiles: {len(results)}; saved: {args.output}')

if __name__=='__main__':
    main()
