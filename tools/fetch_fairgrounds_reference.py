"""Download the official Illinois venue plan for local geometry reference."""
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
URL='https://statefair.illinois.gov/content/dam/soi/en/web/statefair/info/documents/isfmap.pdf'
if __name__=='__main__':
    req=urllib.request.Request(URL,headers={'User-Agent':'RacingSimulator-local-map-import/1.0'})
    with urllib.request.urlopen(req,timeout=40) as response:raw=response.read()
    dest=ROOT/'data/track_maps/sources/illinois-official-map.pdf'
    dest.write_bytes(raw)
    print(dest)
