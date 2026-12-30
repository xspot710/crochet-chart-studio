import {test} from "node:test";
import assert from "node:assert/strict";
import {normalizeHex, readYarns, saveYarns, selectedColors, colorBudgets, YARN_STORAGE_KEY} from "../static/yarn-state.mjs";

test("color input normalizes HEX shorthand and rejects invalid values",()=>{
  assert.equal(normalizeHex(" #AbC "),"#aabbcc");
  assert.equal(normalizeHex("123456"),"#123456");
  for(const value of [null,"red","#ff0000ff","<script>","12345",12]) assert.throws(()=>normalizeHex(value));
});
test("library, names, inclusion and active mode survive save/reload",()=>{
  let raw=null;
  const storage={getItem:key=>{assert.equal(key,YARN_STORAGE_KEY);return raw;},setItem:(key,value)=>{assert.equal(key,YARN_STORAGE_KEY);raw=value;}};
  assert.deepEqual(readYarns(storage).library.colors,[]);
  const library={version:1,active:true,colors:[{hex:"#123456",name:"棉線 08",enabled:true},{hex:"#ffffff",name:"米白",enabled:false}]};
  assert.equal(saveYarns(storage,library),true);
  assert.deepEqual(readYarns(storage),{library,warning:""});
  assert.deepEqual(selectedColors(library),["#123456"]);
  library.active=false;saveYarns(storage,library);
  assert.equal(readYarns(storage).library.colors.length,2);
});
test("storage denial and corrupt records do not prevent app startup",()=>{
  const denied={getItem(){throw new Error("blocked");},setItem(){throw new Error("blocked");}};
  assert.equal(saveYarns(denied,{}),false);
  assert.equal(readYarns(denied).library.active,false);
  assert.ok(readYarns(denied).warning);
  for(const raw of ['{','null','{}',JSON.stringify({version:1,active:true,colors:[{hex:"red",name:"a",enabled:true}]}),JSON.stringify({version:1,active:true,colors:[{hex:"#ffffff",name:"a",enabled:true},{hex:"#FFFFFF",name:"b",enabled:false}]})]) {
    const result=readYarns({getItem:()=>raw});assert.equal(result.library.colors.length,0);assert.ok(result.warning);
  }
});
test("color comparisons never exceed the number of available yarns",()=>{
  assert.deepEqual(colorBudgets(2),[2]);assert.deepEqual(colorBudgets(3),[2,3]);
  assert.deepEqual(colorBudgets(5),[2,3,4,5]);assert.deepEqual(colorBudgets(24),[2,3,4,6]);
});
