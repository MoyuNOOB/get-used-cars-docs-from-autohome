import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';
import {FileBlob, SpreadsheetFile} from '@oai/artifact-tool';

const {values: options}=parseArgs({options:{batch:{type:'string'},template:{type:'string'},date:{type:'string'},id:{type:'string'},replace:{type:'boolean',default:false}}});
if(!options.batch || !/^\d{4}-\d{2}-\d{2}$/.test(options.date??'')) throw new Error('Provide --batch and --date YYYY-MM-DD in the user timezone');
const root=path.resolve(options.batch);
const template=options.template??fileURLToPath(new URL('../assets/DF_AUTO_Vehicle_Quotation_Template.xlsx',import.meta.url));
const vehicles=JSON.parse(await fs.readFile(path.join(root,'vehicles.json'),'utf8'));
const preview=path.join(root,'previews'); await fs.mkdir(preview,{recursive:true});
const quoteDate=new Date(options.date+'T00:00:00.000Z');
if(Number.isNaN(quoteDate.valueOf()) || quoteDate.toISOString().slice(0,10)!==options.date) throw new Error('Invalid quotation date');
const navy='#0D2742',pale='#E8EEF4';
const excelDate=s=>{const m=s?.match(/(\d{4})年(\d{2})月/);return m?new Date(Date.UTC(+m[1],+m[2]-1,1)):s;};
for(const v of vehicles.filter(v=>v.params.length && (!options.id || v.id===options.id))){
  const target=path.join(v.folder,`DF_AUTO_Quotation_${v.id}.xlsx`);
  let exists=false;
  try{await fs.access(target);exists=true;}catch(error){if(error.code!=='ENOENT')throw error;}
  if(exists && !options.replace){console.log('EXISTS_REQUIRES_AUDIT',v.id);continue;}
  if(exists){const backup=path.join(root,'superseded-quotes');await fs.mkdir(backup,{recursive:true});await fs.copyFile(target,path.join(backup,`${v.id}-${Date.now()}.xlsx`));}
  if(!v.photos.length) throw new Error('Missing approved photographs: '+v.id);
  const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(template));
  const sh=wb.worksheets.getItem('Quotation Template');
  if(v===vehicles[0]){
    console.log((await wb.inspect({kind:'sheet',include:'id,name',maxChars:1200})).ndjson);
    const orig=await wb.render({sheetName:sh.name,range:'A1:H32',scale:1,format:'png'});
    await fs.writeFile(path.join(preview,'template.png'),new Uint8Array(await orig.arrayBuffer()));
  }
  sh.getRange('E5').values=[[v.brandEnglish]];
  sh.getRange('E7').values=[[v.title.replace(v.series+' ','')]];
  sh.getRange('E7').format.wrapText=true;
  sh.getRange('E7').format.font={name:'Arial',size:10};
  sh.getRange('G8:H8').clear({applyTo:'contents'});
  sh.getRange('G10').values=[[quoteDate]];
  sh.getRange('G10').setNumberFormat('yyyy-mm-dd');
  sh.getRange('G12').values=[[v.series+'-'+v.id]];
  sh.getRange('D18').values=[[1]];
  sh.getRange('A4').clear({applyTo:'contents'});
  for(const cell of ['A26','D26','G26'])sh.getRange(cell).clear({applyTo:'contents'});
  const mainIndex=v.mainPhoto?v.photos.indexOf(v.mainPhoto):0;
  if(mainIndex<0) throw new Error('Reviewed main photo missing from delivery: '+v.id);
  const indexes=[...new Set([mainIndex,2,6,7,...v.photos.map((_,index)=>index)])].filter(index=>index<v.photos.length).slice(0,4);const positions=indexes.map((photoIndex,index)=>({p:photoIndex,...[{row:3,col:0,w:360,h:270},{row:25,col:0,w:250,h:187.5},{row:25,col:3,w:230,h:172.5},{row:25,col:6,w:150,h:112.5}][index]}));
  for(const x of positions){
    const data=await fs.readFile(v.photos[x.p]);
    const sourceSize=v.photoSizes?.[x.p]??[4,3];
    const fit=Math.min(x.w/sourceSize[0],x.h/sourceSize[1]);
    sh.images.add({dataUrl:'data:image/jpeg;base64,'+data.toString('base64'),anchor:{from:{row:x.row,col:x.col,rowOffsetPx:8,colOffsetPx:6},extent:{widthPx:sourceSize[0]*fit,heightPx:sourceSize[1]*fit}}});
  }
  sh.mergeCells('A34:H34');sh.getRange('A34').values=[['VEHICLE INFORMATION']];
  sh.getRange('A34:H34').format={fill:navy,font:{color:'#FFFFFF',bold:true,size:11},rowHeightPx:28};
  const fields=[[v.newPriceKind==='msrp'?'指导价（厂商价，不含购置税，CNY）':v.newPriceKind==='tax'?'指导价（新车含税价，CNY）':'指导价（未提供，CNY）',v.newPrice],['车商定价（CNY）',v.askingPrice],['汽车之家链接',v.url],['Registration date / 上牌时间',excelDate(v.basic['上牌时间'])],['Mileage / 表显里程 (km)',v.mileageKm??(()=>{const match=v.basic['表显里程']?.match(/([\d.]+)\s*(万)?\s*公里/);return match?Math.round(Number(match[1])*(match[2]?10000:1)):null;})()],['Location / 车辆所在地',v.basic['所在地']],['Transmission / 变速箱',v.basic['变速箱']],['Engine / 发动机',v.basic['发动机']],['Emission / 排放标准',v.basic['排放标准']],['Exterior color / 车身颜色',v.basic['车身颜色']],['Ownership transfers / 过户次数',v.basic['过户次数']],['Inspection due / 年检到期',v.basic['年检到期']],['Insurance due / 保险到期',v.basic['保险到期']]];
  fields.forEach(([label,value],i)=>{
    const r=i+35;sh.mergeCells(`A${r}:C${r}`);sh.mergeCells(`D${r}:H${r}`);
    sh.getRange(`A${r}`).values=[[label]];sh.getRange(`D${r}`).values=[[value??'']];
    sh.getRange(`A${r}:H${r}`).format={font:{name:'Arial',size:10},rowHeightPx:29,verticalAlignment:'center',wrapText:true};
    sh.getRange(`A${r}:C${r}`).format.fill=pale;
  });
  sh.getRange('D35:D36').setNumberFormat('"¥"#,##0');
  if(v.newPriceKind==='msrp')sh.getRange('A35:H35').format.rowHeightPx=44;
  sh.getRange('D38').setNumberFormat('yyyy-mm');sh.getRange('D39').setNumberFormat('#,##0');
  sh.getRange('D37').format.font={color:'#0563C1',size:10};
  sh.mergeCells('A49:H49');sh.getRange('A49').values=[['Source prices are in CNY. Dealer asking price excludes transfer fees where stated. FOB price is pending.']];
  sh.getRange('A49:H49').format={font:{size:9,color:'#64748B'},wrapText:true,rowHeightPx:30};
  const det=wb.worksheets.add('详细技术参数');det.showGridLines=false;det.tabColor=navy;
  det.getRange(`A1:C${v.params.length+7}`).format={font:{name:'Arial',size:11},rowHeightPx:30,verticalAlignment:'center',wrapText:true};
  det.getRange('A:A').format.columnWidthPx=150;det.getRange('B:B').format.columnWidthPx=300;det.getRange('C:C').format.columnWidthPx=520;
  det.mergeCells('A1:C1');det.getRange('A1').values=[[v.title]];
  det.getRange('A1:C1').format={fill:navy,font:{size:16,bold:true,color:'#FFFFFF'},rowHeightPx:44};
  det.mergeCells('A2:C2');det.getRange('A2').values=[['配置状况：● 标配  ○ 选配  - 无。以下参数配置信息仅供参考，实际参数以卖家售卖车辆为准。']];
  det.getRange('A2:C2').format.rowHeightPx=34;
  det.mergeCells('A3:C3');det.getRange('A3').values=[['来源：https://www.che168.com/CarConfig/CarConfig.html?infoid='+v.id]];
  det.getRange('A3:C3').format.font={size:10,color:'#0563C1'};
  det.getRange('A5:C5').values=[['分类','参数','页面原值']];
  det.getRange('A5:C5').format={fill:navy,font:{bold:true,color:'#FFFFFF'},rowHeightPx:32};
  det.getRange(`A6:C${v.params.length+5}`).values=v.params;
  for(let i=0;i<v.params.length;i++){
    const r=i+6;
    if(i%2===0)det.getRange(`A${r}:C${r}`).format.fill='#F5F7F9';
    const lines=Math.max(Math.ceil(v.params[i][1].length/22),Math.ceil(v.params[i][2].length/36));
    if(lines>1)det.getRange(`A${r}:C${r}`).format.rowHeightPx=lines*20+8;
  }
  det.freezePanes.freezeRows(5);
  wb.recalculate();
  const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:100},summary:'final formula error scan'});
  console.log(v.id,'ERROR_SCAN',errors.ndjson);
  console.log(v.id,(await wb.inspect({kind:'table',range:`'${sh.name}'!D35:H39`,include:'values',tableMaxRows:5,tableMaxCols:5,maxChars:1700})).ndjson);
  for(const [sheet,range,suffix] of [[sh.name,'A1:H49','quote'],[det.name,'A1:C20','detail']]){
    const p=await wb.render({sheetName:sheet,range,scale:1,format:'png'});await fs.writeFile(path.join(preview,`${v.id}-${suffix}.png`),new Uint8Array(await p.arrayBuffer()));
  }
  const out=await SpreadsheetFile.exportXlsx(wb);await out.save(path.join(v.folder,`DF_AUTO_Quotation_${v.id}.xlsx`));
  const sidecar=path.join(v.folder,`DF_AUTO_Quotation_${v.id}.xlsx.inspect.ndjson`);
  try{await fs.rename(sidecar,path.join(root,path.basename(sidecar)));}catch(e){if(e.code!=='ENOENT')throw e;}
  console.log('SAVED',v.id,v.photos.length,v.params.length);
}

