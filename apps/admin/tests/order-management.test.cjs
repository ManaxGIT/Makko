const {test}=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), ts=require('typescript');
class ApiError extends Error {constructor(status,message){super(message);this.status=status;}}
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject};};
const pack=(id,orderCount=0)=>({id,orderCount,weekStart:'2026-11-09',deliveryDeadline:'2026-11-08T23:59:59+07:00',publishedAt:'2026-10-29T00:00:00+07:00',ingredients:[{name:id,quantity:'1 kg'}]});
function harness(status='accepted'){
 const order={id:'11111111-1111-4111-8111-111111111111',type:'weekly',status,title:'Gói thử'}; let busy=false; const changes=[];
 let cursor=0,tree;const slots=[],effects=[],calls=[],denials=[];
 const jsx=(type,props)=>({type,props});
 const hooks={useState(v){const i=cursor++;if(!(i in slots))slots[i]=typeof v==='function'?v():v;return [slots[i],value=>slots[i]=typeof value==='function'?value(slots[i]):value];},useRef(v){const i=cursor++;return slots[i]??(slots[i]={current:v});},useEffect(fn,deps=[]){const i=cursor++;if(!slots[i]||deps.some((v,j)=>!Object.is(v,slots[i].deps[j]))){const old=slots[i];slots[i]={deps,cleanup:old?.cleanup};effects.push(()=>{old?.cleanup?.();slots[i].cleanup=fn();});}}};
 const context={exports:{},Date,Intl,AbortController,document:{},require(name){if(name==='react')return hooks;if(name==='react/jsx-runtime')return {jsx,jsxs:jsx};if(name==='./Overlay')return {Overlay:'Overlay'};if(name==='./api')return {ApiError,api(path,signal,body,user){const d=deferred();calls.push({path,signal,body,user,...d});return d.promise;}};if(name==='./weeklyMenuForm')return {menuDate:n=>new Date(n).toISOString().slice(0,10),weekSchedule:()=>({registerBy:Date.parse('2099-01-01')})};throw Error(name);}};
 vm.runInNewContext(ts.transpileModule(fs.readFileSync(`${__dirname}/../src/OrderManagement.tsx`,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText,context);
 function nodes(n){if(!n||typeof n!=='object')return [];if(Array.isArray(n))return n.flatMap(nodes);return [n,...nodes(n.props?.children)];}
 function render(){cursor=0;tree=context.exports.OrderManagement({order,userId:'admin',busy,setBusy:v=>busy=v,onChanged:v=>changes.push(v),onError:e=>e.message});while(effects.length)effects.shift()();}
 function button(text,index=0){return nodes(tree).filter(n=>n.type==='button'&&n.props.children===text)[index];}
 render();return {calls,changes,denials,render,button,nodes:()=>nodes(tree),click(text,index){const b=button(text,index);assert.ok(b,'Missing '+text);assert.ok(!b.props.disabled,'Disabled '+text);b.props.onClick();render();},async settle(){await new Promise(setImmediate);render();},async load(items,total=items.length){calls.at(-1).resolve({items,total});await this.settle();}};
}

test('cancel has separate confirmation, prevents duplicates and uses account scoped RPC',async()=>{
 const h=harness();h.click('Hủy đơn');assert.equal(h.calls.length,0);
 const confirm=h.button('Xác nhận hủy');confirm.props.onClick();confirm.props.onClick();h.render();
 assert.equal(h.calls.length,1);assert.equal(h.calls[0].user,'admin');
 assert.equal(h.calls[0].path,'/admin/orders/weekly/11111111-1111-4111-8111-111111111111/cancel');
 assert.equal(h.calls[0].body.expectedStatus,'accepted');
 h.calls[0].resolve({});await h.settle();assert.deepEqual(h.changes,[false]);
});
test('permanent deletion is available for completed orders and requires the correct code',async()=>{
 const h=harness('completed');assert.equal(h.button('Hủy đơn'),undefined);
 h.click('Xóa vĩnh viễn');assert.equal(h.calls.length,0);
 assert.equal(h.button('Xóa vĩnh viễn',1).props.disabled,true);
 h.nodes().find(n=>n.type==='input').props.onChange({target:{value:'wrong'}});h.render();
 assert.equal(h.button('Xóa vĩnh viễn',1).props.disabled,true);
 h.nodes().find(n=>n.type==='input').props.onChange({target:{value:'11111111'}});h.render();h.click('Xóa vĩnh viễn',1);
 assert.equal(h.calls.length,1);assert.equal(h.calls[0].body.confirmationId,'11111111-1111-4111-8111-111111111111');
 h.calls[0].resolve({});await h.settle();assert.deepEqual(h.changes,[true]);
});
test('back does not mutate and conflicts preserve detail without reporting success',async()=>{
 const h=harness();h.click('Hủy đơn');h.click('Quay lại');assert.equal(h.calls.length,0);
 h.click('Hủy đơn');h.click('Xác nhận hủy');h.calls[0].reject(new ApiError(409,'Đơn đã thay đổi'));await h.settle();
 assert.deepEqual(h.changes,[]);assert.ok(h.nodes().some(n=>n.props?.role==='alert'));
});
