// Export typed tables through Artifact Tool, preserving exact observation values.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const modules=process.env.ARTIFACT_NODE_MODULES;
const require=modules ? createRequire(path.join(modules,'_resolve.cjs')) : createRequire(import.meta.url);
const {Workbook}=await import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
const out=path.join(root,'data/processed/eu/comprehensive');
const payload=JSON.parse(await fs.readFile(path.join(out,'export_payload.json'),'utf8'));
const encode=v=>{const s=String(v??'');return /[",\r\n]/.test(s)?`"${s.replace(/"/g,'""')}"`:s;};
const outputs=[];
for(const table of payload.tables){
 const wb=Workbook.create();
 const sheet=wb.worksheets.add('Data');
 const matrix=[table.fields,...table.rows.map(r=>table.fields.map(k=>r[k]??null))];
 // Bounded block writes avoid per-cell mutations and let the authoring engine
 // retain numbers and booleans as typed values before CSV serialization.
 for(let i=0;i<matrix.length;i+=1000){
  const block=matrix.slice(i,i+1000);
  sheet.getRangeByIndexes(i,0,block.length,table.fields.length).values=block;
 }
 wb.recalculate();
 let text='\uFEFF';
 for(let i=0;i<matrix.length;i+=1000){
  const actual=sheet.getRangeByIndexes(i,0,Math.min(1000,matrix.length-i),table.fields.length).values;
  for(let r=0;r<actual.length;r++)for(let c=0;c<table.fields.length;c++){
   if(encode(actual[r]?.[c])!==encode(matrix[i+r][c]))throw new Error(`Value changed: ${table.stem}:${i+r}:${c}`);
  }
  text+=actual.map(row=>row.map(encode).join(',')).join('\r\n')+'\r\n';
 }
 const name=`${table.stem}.csv`;
 await fs.writeFile(path.join(out,name),text);
 const result={path:`data/processed/eu/comprehensive/${name}`,rows:matrix.length-1,
   columns:table.fields.length,sha256:crypto.createHash('sha256').update(text).digest('hex')};
 outputs.push(result);
 console.log(JSON.stringify(result));
}
await fs.writeFile(path.join(out,'collection.metadata.json'),JSON.stringify({...payload.metadata,
 outputs,authoring_engine:'@oai/artifact-tool',encoding:'UTF-8 with BOM',delimiter:','},null,2)+'\n');
