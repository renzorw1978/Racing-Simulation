"""Authored Illinois one-mile outline referenced to the official venue plan.

Reference pixels correspond to the locally retained PDF rendered at 2x scale.
This approximates the mapped outline, not surveyed centerline coordinates.
"""
import json
import math
from build_track_maps import DEST

URL='https://statefair.illinois.gov/content/dam/soi/en/web/statefair/info/documents/isfmap.pdf'
ANCHORS=[(588,637),(627,717),(661,778),(689,813),(732,831),(779,831),
         (821,812),(850,781),(864,742),(860,701),(845,662),(800,550),
         (756,439),(736,401),(700,373),(658,363),(613,367),(571,388),
         (540,420),(523,458),(524,499),(538,537)]


def main():
    points=[]
    for i,p1 in enumerate(ANCHORS):
        p0,p2,p3=ANCHORS[i-1],ANCHORS[(i+1)%len(ANCHORS)],ANCHORS[(i+2)%len(ANCHORS)]
        for j in range(8):
            t=j/8
            points.append(tuple(.5*((2*p1[k])+(-p0[k]+p2[k])*t+
                (2*p0[k]-5*p1[k]+4*p2[k]-p3[k])*t*t+
                (-p0[k]+3*p1[k]-3*p2[k]+p3[k])*t*t*t) for k in range(2)))
    cx=sum(x for x,y in points)/len(points);cy=sum(y for x,y in points)/len(points)
    angle=.5*math.atan2(2*sum((x-cx)*(y-cy) for x,y in points),sum((x-cx)**2-(y-cy)**2 for x,y in points))
    def rotate(p):
        x,y=p[0]-cx,p[1]-cy
        return x*math.cos(angle)+y*math.sin(angle),-x*math.sin(angle)+y*math.cos(angle)
    if rotate(points[0])[1]<0:angle+=math.pi
    rotated=[rotate(p) for p in points];xs,ys=zip(*rotated)
    scale=min(620/(max(xs)-min(xs)),275/(max(ys)-min(ys)))
    mx,my=(max(xs)+min(xs))/2,(max(ys)+min(ys))/2
    line=[[round(400+(x-mx)*scale,2),round(212+(y-my)*scale,2)] for x,y in rotated]
    line.append(line[0])
    cumulative=[0.0]
    for a,b in zip(line,line[1:]):cumulative.append(cumulative[-1]+math.dist(a,b))
    def sample(fraction,inset):
        distance=(fraction%1)*cumulative[-1]
        index=next(i for i in range(1,len(cumulative)) if cumulative[i]>=distance)
        a,b=line[index-1],line[index];size=cumulative[index]-cumulative[index-1];u=(distance-cumulative[index-1])/size
        # Negative signed-area ring: inward is the right-hand normal.
        return [round(a[0]+u*(b[0]-a[0])+(b[1]-a[1])/size*inset,2),
                round(a[1]+u*(b[1]-a[1])-(b[0]-a[0])/size*inset,2)]
    pit=[sample(-.17+.34*i/40,32*min(1,i/5,(40-i)/5)) for i in range(41)]
    data=dict(id='illinois',name='Illinois State Fairgrounds',view_box=[0,0,800,430],
        racing_line=line,pit_lane=pit,track_width=40,lane_spacing=8,label=[400,195],
        source=dict(provider='Illinois State Fair',attribution='Layout reference: Illinois State Fair',url=URL,
            modifications='Authored simplified outline referenced to the official venue plan. Not surveyed centerline geometry. Schematic pit lane and approximate finish placement.'),
        notes='Venue-plan approximation of the ONE-MILE TRACK, not the separate half-mile track. Pit lane is schematic.')
    (DEST/'illinois.json').write_text(json.dumps(data,indent=2)+'\n')
    manifest=json.loads((DEST/'manifest.json').read_text())
    manifest=[entry for entry in manifest if entry['id']!='illinois']
    manifest.append(dict(id='illinois',name=data['name'],file='illinois.json'))
    (DEST/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('Built Illinois venue-plan approximation;',len(manifest),'total maps')


if __name__=='__main__':main()
