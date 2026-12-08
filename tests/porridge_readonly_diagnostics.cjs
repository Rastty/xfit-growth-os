// Diagnostic-only preloader: retain original assertions, never log URLs or product strings.
const assert=require('node:assert/strict');
for(const method of ['equal','deepEqual','ok']){
  const original=assert[method];
  assert[method]=function(...args){
    try{return original.apply(this,args);}
    catch(error){
      const site=(String(error.stack||'').match(/porridge_comparison_mobile\.cjs:(\d+):(\d+)/)||[]).slice(1);
      const [actual,expected]=args;
      const shape=value=>Array.isArray(value)?{type:'array',length:value.length}:
        typeof value==='string'?{type:'string',length:value.length}:
        typeof value==='number'||typeof value==='boolean'?{type:typeof value,value}:{type:typeof value};
      const spaces=t=>t.replace(/\s+/gu,'');
      console.error(JSON.stringify({state:'PORRIDGE_MOBILE_ASSERT_DIAGNOSTIC',method,line:site[0]||null,
        actual:shape(actual),expected:method==='ok'?undefined:shape(expected),
        equalIgnoringWhitespace:typeof actual==='string'&&typeof expected==='string'?spaces(actual)===spaces(expected):undefined}));
      throw error;
    }
  };
}
