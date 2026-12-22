const assert = require('node:assert/strict');
const {findItems,svg}=require('./search.js');
for(const [q, expected] of [
 ['上周那张蓝色沙发',['sofa']],['蓝色那张',['sofa','chair']],['上周的猫猫点头',['cat']],
 ['本周的单椅',['chair']],['红色沙发',[]],['',[]],['这周的沙发',[]],['上个星期的表情',['cat']]
]){
 const hits=findItems(q);
 assert.deepEqual(hits.map(x=>x.id),expected);
 for(const item of hits) assert.ok(svg(item).startsWith('<svg'));
}
console.log('8 demo queries passed');
