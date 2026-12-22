// Synthetic, explicitly tagged fixtures. All dates are relative to a fixed demo day.
const items = [
  {id:'sofa', date:'12 月 16 日', name:'蓝色双人沙发', tags:['上周','蓝色','沙发','客厅'], color:'#365a9a', bg:'#f7e5c8', art:'<rect x="122" y="78" width="356" height="164" rx="45"/><rect x="86" y="155" width="428" height="118" rx="33"/><rect x="138" y="164" width="324" height="68" rx="18" stroke="#faf2dc" stroke-width="4"/><path d="M300 166v64M138 270v22M462 270v22" stroke="#132a4b" stroke-width="9"/>'},
  {id:'cat',date:'12 月 18 日',name:'猫猫点头',tags:['上周','猫','点头','贴图','表情'],color:'#392c2b',bg:'#ffd575',art:'<path d="M183 90L244 121Q300 105 356 121L417 90V211Q414 291 300 291T183 211Z"/><path d="M241 195h29m60 0h29m-75 30q16 18 32 0" stroke="white" stroke-width="9" fill="none" stroke-linecap="round"/><path d="M300 28v49m-20-18 20 20 20-20" stroke="#392c2b" stroke-width="10" fill="none"/>'},
  {id:'chair',date:'12 月 21 日',name:'蓝色单椅',tags:['本周','蓝色','椅','客厅'],color:'#155b85',bg:'#d6ebd9',art:'<rect x="208" y="42" width="184" height="152" rx="50"/><rect x="188" y="170" width="224" height="57" rx="22"/><path d="M222 219l-12 82m168-82 12 82" stroke="#153941" stroke-width="14"/>'}
];
function findItems(query) {
  const text = query.replaceAll('蓝色','蓝').replaceAll('蓝','蓝色').replaceAll('上个星期','上周').replaceAll('这周','本周').replaceAll('这星期','本周');
  const vocab = new Set(items.flatMap(x=>x.tags));
  const terms = [...vocab].filter(t=>text.includes(t));
  if (!terms.length || /红色|绿色|黄色|黑色|白色|去年|上月|昨天|上上周/.test(text)) return [];
  return items.filter(x=>terms.every(t=>x.tags.includes(t)));
}
function svg(x) {
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 340" width="600" height="340"><rect width="600" height="340" fill="'+x.bg+'"/><g fill="'+x.color+'">'+x.art+'</g></svg>';
}
if (typeof module !== 'undefined') module.exports={findItems,svg};
