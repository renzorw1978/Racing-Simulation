const assert = require('node:assert/strict');
const {compare} = require('./flask_ui/static/market_sort.js');
const make = (name, grade, age, stars, chance, signed=false) => ({name, age, stars,
    grades:{Consistency:grade}, signed, status:signed?'Signed · Team':'Free agent',
    quotes:{'1':{offers:{'100':{chance}}}}});
const rows=[make('A Driver','B+',25,'★★★★☆',55), make('B Driver','A-',21,'★★★★★',90),
    make('C Driver','F',32,'★★☆☆☆',10),make('D Driver','A+',28,'★★★★★',0,true)];
const sorted=(key,descending)=>[...rows].sort((a,b)=>compare(a,b,key,descending,1)).map(r=>r.name);
assert.deepEqual(sorted('grade:Consistency',true),['D Driver','B Driver','A Driver','C Driver']);
assert.deepEqual(sorted('grade:Consistency',false),['C Driver','A Driver','B Driver','D Driver']);
assert.deepEqual(sorted('age',false),['B Driver','A Driver','D Driver','C Driver']);
assert.deepEqual(sorted('overall',true),['B Driver','D Driver','A Driver','C Driver']);
assert.deepEqual(sorted('chance',true),['B Driver','A Driver','C Driver','D Driver']);
assert.deepEqual(sorted('chance',false),['C Driver','A Driver','B Driver','D Driver']);
assert.deepEqual(sorted('potential',true),['A Driver','B Driver','C Driver','D Driver']);
assert.deepEqual(sorted('name',true),['D Driver','C Driver','B Driver','A Driver']);
assert.equal(sorted('status',false).at(-1),'D Driver');
assert.equal(compare(make('Unknown','?',30,'★★★☆☆',10),rows[0],'grade:Consistency',true,1),1);
console.log('Market sorting: grade order, reverse order, age, stars, odds, unavailable values, hidden potential and names passed.');
