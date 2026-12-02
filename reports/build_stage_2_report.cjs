const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, ImageRun, HeadingLevel, AlignmentType,
  LevelFormat, Table, TableRow, TableCell, WidthType, BorderStyle,
} = require('docx');
const JSZip = require('jszip');

const source = process.argv[2] || path.join(__dirname, 'Отчет_НИР_Этап_2_АРМ_ГС.md');
const output = process.argv[3] || path.join(__dirname, 'Отчет_НИР_Этап_2_АРМ_ГС.docx');
const template = process.argv[4] || 'z:\\НИО-10\\АРМ ГС\\02. Отчеты НИР\\2026 год\\1 этап\\Отчет_Этап 1_АРМ_ГС_2026-НК.docx';
if (!fs.existsSync(source)) throw new Error(`Не найден файл отчета: ${source}`);
if (!fs.existsSync(template)) throw new Error(`Не найден образец оформления первого этапа: ${template}`);
if (fs.existsSync(output) && process.env.OVERWRITE_REPORT !== '1') throw new Error(`Файл уже существует; для повторной сборки задайте OVERWRITE_REPORT=1: ${output}`);

const text = fs.readFileSync(source, 'utf8');
const lines = text.replace(/\r\n/g, '\n').split('\n');
const dividerIndex = lines.findIndex(line => /^---+$/.test(line.trim()));
if (dividerIndex < 0) throw new Error('В Markdown не найдена граница титульного листа.');
const children = [];
const bodyWidth = 9356;
const borders = {
  top: { style: BorderStyle.SINGLE, size: 4, color: '666666' },
  bottom: { style: BorderStyle.SINGLE, size: 4, color: '666666' },
  left: { style: BorderStyle.SINGLE, size: 4, color: '666666' },
  right: { style: BorderStyle.SINGLE, size: 4, color: '666666' },
  insideHorizontal: { style: BorderStyle.SINGLE, size: 4, color: '666666' },
  insideVertical: { style: BorderStyle.SINGLE, size: 4, color: '666666' },
};
const bodySpacing = { before: 0, after: 0, line: 240 };
const bodyIndent = { firstLine: 709 };

function inlineRuns(value, options = {}) {
  const parts = String(value).split(/(`[^`]+`|\*\*[^*]+\*\*)/g).filter(Boolean);
  return parts.map(part => {
    const code = part.startsWith('`') && part.endsWith('`');
    const strong = part.startsWith('**') && part.endsWith('**');
    return new TextRun({
      text: code || strong ? part.slice(code ? 1 : 2, code ? -1 : -2) : part,
      font: code ? 'Courier New' : 'Times New Roman',
      size: code ? 20 : (options.size || 26),
      bold: Boolean(options.bold || strong),
      color: '000000',
    });
  });
}

function paragraph(value, options = {}) {
  return new Paragraph({
    alignment: options.alignment || AlignmentType.JUSTIFIED,
    heading: options.heading,
    pageBreakBefore: options.pageBreakBefore,
    spacing: options.spacing || bodySpacing,
    indent: options.indent === undefined ? bodyIndent : options.indent,
    numbering: options.numbering,
    children: inlineRuns(value, { bold: options.bold, size: options.size }),
  });
}

function cellsFromLine(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(value => value.trim());
}

function addScreenshot(caption, relativePath) {
  const imagePath = path.resolve(path.dirname(source), relativePath);
  if (!fs.existsSync(imagePath)) throw new Error(`Не найден файл снимка экрана: ${imagePath}`);
  const data = fs.readFileSync(imagePath);
  const pngSignature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  if (data.length < 24 || !data.subarray(0, 8).equals(pngSignature)) {
    throw new Error(`Поддерживаются PNG-снимки экрана: ${imagePath}`);
  }
  const originalWidth = data.readUInt32BE(16);
  const originalHeight = data.readUInt32BE(20);
  const scale = Math.min(620 / originalWidth, 470 / originalHeight, 1);
  const width = Math.round(originalWidth * scale);
  const height = Math.round(originalHeight * scale);
  children.push(new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 120, after: 60, line: 240 },
    indent: {},
    children: [new ImageRun({
      type: 'png',
      data,
      transformation: { width, height },
      altText: { name: caption, description: caption, title: caption },
    })],
  }));
  children.push(new Paragraph({
    style: '732b',
    alignment: AlignmentType.CENTER,
    children: [new TextRun(caption)],
  }));
}

function addTable(rows) {
  const count = rows[0].length;
  const colWidths = count === 2 ? [3100, bodyWidth - 3100] : Array(count).fill(Math.floor(bodyWidth / count));
  if (count > 2) colWidths[count - 1] += bodyWidth - colWidths.reduce((sum, value) => sum + value, 0);
  const tableRows = rows.map((row, rowIndex) => new TableRow({
    tableHeader: rowIndex === 0,
    cantSplit: true,
    children: row.map((cell, colIndex) => new TableCell({
      width: { size: colWidths[colIndex], type: WidthType.DXA },
      borders,
      margins: { top: 70, bottom: 70, left: 90, right: 90 },
      children: [new Paragraph({
        alignment: AlignmentType.LEFT,
        spacing: { before: 0, after: 0, line: 220 },
        children: inlineRuns(cell, { bold: rowIndex === 0, size: 22 }),
      })],
    })),
  }));
  children.push(new Table({
    width: { size: bodyWidth, type: WidthType.DXA },
    columnWidths: colWidths,
    rows: tableRows,
    borders,
  }));
  children.push(new Paragraph({ spacing: { before: 0, after: 120, line: 240 } }));
}

const frontMatterHeadings = new Set([
  'РЕФЕРАТ', 'СОДЕРЖАНИЕ', 'ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ', 'ВВЕДЕНИЕ', 'ЗАКЛЮЧЕНИЕ',
]);
let inContents = false;

for (let i = dividerIndex + 1; i < lines.length; i += 1) {
  const raw = lines[i].trim();
  if (!raw) continue;
  if (/^---+$/.test(raw)) {
    children.push(new Paragraph({ spacing: { before: 120, after: 120, line: 240 } }));
    continue;
  }
  const image = raw.match(/^!\[([^\]]+)\]\(([^)]+)\)$/);
  if (image) {
    addScreenshot(image[1], image[2]);
    continue;
  }
  if (inContents && !raw.startsWith('#')) {
    const subsection = /^\d+\.\d+\s/.test(raw);
    children.push(paragraph(raw, {
      alignment: AlignmentType.LEFT,
      size: 22,
      indent: { left: subsection ? 360 : 0 },
      spacing: { before: 0, after: 0, line: 240 },
    }));
    continue;
  }
  if (raw.startsWith('|')) {
    const tableLines = [];
    while (i < lines.length && lines[i].trim().startsWith('|')) {
      const row = cellsFromLine(lines[i]);
      if (!row.every(cell => /^:?-{3,}:?$/.test(cell))) tableLines.push(row);
      i += 1;
    }
    i -= 1;
    if (tableLines.length > 1) addTable(tableLines);
    continue;
  }
  const heading = raw.match(/^(#{1,6})\s+(.*)$/);
  if (heading) {
    const level = heading[1].length;
    const value = heading[2];
    const isFrontMatter = frontMatterHeadings.has(value.toUpperCase());
    if (isFrontMatter) {
      if (value.toUpperCase() === 'СОДЕРЖАНИЕ') inContents = true;
      if (value.toUpperCase() === 'ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ') inContents = false;
      children.push(paragraph(value, {
        alignment: AlignmentType.CENTER,
        heading: HeadingLevel.HEADING_1,
        bold: true,
        indent: {},
        spacing: { before: 0, after: 0, line: 240 },
        pageBreakBefore: value.toUpperCase() !== 'РЕФЕРАТ',
      }));
    } else if (level === 2) {
      children.push(paragraph(value, {
        heading: HeadingLevel.HEADING_1,
        bold: true,
        indent: {},
        spacing: { before: 0, after: 120, line: 240 },
        pageBreakBefore: true,
      }));
    } else {
      children.push(paragraph(value, {
        heading: HeadingLevel.HEADING_2,
        bold: true,
        indent: {},
        spacing: { before: 120, after: 60, line: 240 },
      }));
    }
    continue;
  }
  const bullet = raw.match(/^[-*]\s+(.*)$/);
  if (bullet) {
    children.push(paragraph(bullet[1], {
      indent: { left: 709, hanging: 360 },
      numbering: { reference: 'bullets', level: 0 },
    }));
    continue;
  }
  const numbered = raw.match(/^\d+\.\s+(.*)$/);
  if (numbered) {
    children.push(paragraph(numbered[1], {
      indent: { left: 709, hanging: 360 },
      numbering: { reference: 'numbers', level: 0 },
    }));
    continue;
  }
  if (/^\*\*.*\*\*$/.test(raw)) {
    children.push(paragraph(raw.slice(2, -2), {
      alignment: AlignmentType.CENTER,
      bold: true,
      indent: {},
    }));
    continue;
  }
  children.push(paragraph(raw));
}

const doc = new Document({
  styles: {
    default: {
      document: {
        run: { font: 'Times New Roman', size: 26, color: '000000' },
        paragraph: { alignment: AlignmentType.JUSTIFIED, spacing: bodySpacing },
      },
    },
    heading1: {
      run: { font: 'Times New Roman', size: 26, bold: true, color: '000000' },
      paragraph: { keepNext: true, spacing: { before: 0, after: 120, line: 240 } },
    },
    heading2: {
      run: { font: 'Times New Roman', size: 26, bold: true, color: '000000' },
      paragraph: { keepNext: true, spacing: { before: 120, after: 60, line: 240 } },
    },
  },
  numbering: { config: [
    { reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 709, hanging: 360 } } } }] },
    { reference: 'numbers', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 709, hanging: 360 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1701, right: 850 } } },
    children,
  }],
});

function getBodyContent(documentXml) {
  const open = documentXml.match(/<w:body\b[^>]*>/);
  const closeIndex = documentXml.lastIndexOf('</w:body>');
  if (!open || closeIndex < 0) throw new Error('В DOCX не найден элемент w:body.');
  return documentXml.slice(open.index + open[0].length, closeIndex);
}

function paragraphStartBefore(xml, index) {
  return Math.max(xml.lastIndexOf('<w:p ', index), xml.lastIndexOf('<w:p>', index));
}

function getPageOneCover(templateBody) {
  const sectionBreak = /<w:sectPr\b[\s\S]*?<\/w:sectPr>/.exec(templateBody);
  if (!sectionBreak) throw new Error('В образце не найден разрыв раздела после титульного листа.');
  const paragraphStart = paragraphStartBefore(templateBody, sectionBreak.index);
  const paragraphEnd = templateBody.indexOf('</w:p>', sectionBreak.index);
  if (paragraphStart < 0 || paragraphEnd < 0) throw new Error('Не удалось извлечь титульный лист образца.');
  return templateBody.slice(0, paragraphEnd + '</w:p>'.length);
}

function replaceParagraphText(xml, predicate, replacement) {
  let replaced = false;
  const result = xml.replace(/<w:p\b[\s\S]*?<\/w:p>/g, paragraphXml => {
    if (replaced) return paragraphXml;
    const values = [...paragraphXml.matchAll(/<w:t\b[^>]*>([\s\S]*?)<\/w:t>/g)].map(match => match[1]);
    const plain = values.join('').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&#39;/g, "'").replace(/&quot;/g, '"');
    if (!predicate(plain)) return paragraphXml;
    let first = true;
    replaced = true;
    return paragraphXml.replace(/(<w:t\b[^>]*>)([\s\S]*?)(<\/w:t>)/g, (match, open, value, close) => {
      if (first) {
        first = false;
        return `${open}${replacement.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')}${close}`;
      }
      return `${open}${close}`;
    });
  });
  if (!replaced) throw new Error('В титульном листе образца не найдена строка, подлежащая замене.');
  return result;
}

async function importGeneratedImages(generatedZip, templateZip, body) {
  const generatedRelationshipsFile = generatedZip.file('word/_rels/document.xml.rels');
  if (!generatedRelationshipsFile) return body;
  const generatedRelationships = await generatedRelationshipsFile.async('string');
  const imageRelationships = [...generatedRelationships.matchAll(/<Relationship\b[^>]*\/>/g)]
    .map(match => match[0])
    .filter(tag => /Type="[^"]*\/image"/.test(tag));
  if (!imageRelationships.length) return body;

  let templateRelationships = await templateZip.file('word/_rels/document.xml.rels').async('string');
  const usedIds = [...templateRelationships.matchAll(/\bId="rId(\d+)"/g)].map(match => Number(match[1]));
  let nextId = Math.max(0, ...usedIds) + 1;
  const additions = [];
  let imageNumber = 1;

  for (const relationship of imageRelationships) {
    const oldId = relationship.match(/\bId="([^"]+)"/)?.[1];
    const target = relationship.match(/\bTarget="([^"]+)"/)?.[1];
    const type = relationship.match(/\bType="([^"]+)"/)?.[1];
    if (!oldId || !target || !type) throw new Error('Некорректная связь изображения в сформированном DOCX.');
    const sourcePart = generatedZip.file(`word/${target}`);
    if (!sourcePart) throw new Error(`Не найден файл изображения DOCX: ${target}`);
    const extension = path.extname(target).slice(1).toLowerCase();
    const newTarget = `media/stage2_screenshot_${imageNumber}.${extension}`;
    const newId = `rId${nextId}`;
    templateZip.file(`word/${newTarget}`, await sourcePart.async('nodebuffer'));
    additions.push(`<Relationship Id="${newId}" Type="${type}" Target="${newTarget}"/>`);
    body = body.replace(new RegExp(`r:embed="${oldId}"`, 'g'), `r:embed="${newId}"`);
    nextId += 1;
    imageNumber += 1;
  }

  templateRelationships = templateRelationships.replace('</Relationships>', `${additions.join('')}</Relationships>`);
  templateZip.file('word/_rels/document.xml.rels', templateRelationships);

  const contentTypes = await templateZip.file('[Content_Types].xml').async('string');
  const extensions = new Set(imageRelationships.map(tag => {
    const target = tag.match(/\bTarget="([^"]+)"/)?.[1] || '';
    return path.extname(target).slice(1).toLowerCase();
  }));
  const missingDefaults = [...extensions]
    .filter(extension => !new RegExp(`<Default\\b[^>]*Extension="${extension}"`).test(contentTypes))
    .map(extension => `<Default Extension="${extension}" ContentType="image/${extension === 'jpg' ? 'jpeg' : extension}"/>`);
  if (missingDefaults.length) {
    templateZip.file('[Content_Types].xml', contentTypes.replace('</Types>', `${missingDefaults.join('')}</Types>`));
  }
  return body;
}

function mergeStyles(templateStyles, generatedStyles) {
  const existingIds = new Set([...templateStyles.matchAll(/<w:style\b[^>]*w:styleId="([^"]+)"/g)].map(match => match[1]));
  const generated = [...generatedStyles.matchAll(/<w:style\b[\s\S]*?<\/w:style>/g)].map(match => match[0]);
  const additions = generated.filter(style => {
    const id = style.match(/w:styleId="([^"]+)"/)?.[1];
    if (!id || existingIds.has(id)) return false;
    existingIds.add(id);
    return true;
  });
  if (!templateStyles.includes('</w:styles>')) throw new Error('В образце не найден список стилей Word.');
  return templateStyles.replace('</w:styles>', `${additions.join('')}</w:styles>`);
}

Packer.toBuffer(doc).then(async generatedBuffer => {
  const generatedZip = await JSZip.loadAsync(generatedBuffer);
  const templateZip = await JSZip.loadAsync(fs.readFileSync(template));
  const generatedDocument = await generatedZip.file('word/document.xml').async('string');
  const templateDocument = await templateZip.file('word/document.xml').async('string');
  const generatedBody = getBodyContent(generatedDocument);
  const templateBody = getBodyContent(templateDocument);
  const marker = /<w:t\b[^>]*>РЕФЕРАТ<\/w:t>/.exec(generatedBody);
  if (!marker) throw new Error('В сформированном документе не найден раздел «РЕФЕРАТ».');
  const reportStart = paragraphStartBefore(generatedBody, marker.index);
  const generatedSection = generatedBody.lastIndexOf('<w:sectPr');
  if (reportStart < 0 || generatedSection < 0) throw new Error('Не удалось извлечь основной текст отчета.');
  let cover = getPageOneCover(templateBody);
  cover = replaceParagraphText(cover, value => value.includes('Этап 1'), 'Этап 2');
  cover = replaceParagraphText(cover, value => value.includes('ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ'), 'СОЗДАНИЕ ПОДРАЗДЕЛОВ АРМ «ГЕНЕРАЛЬНАЯ СХЕМА»: «ЭКОЛОГИЯ» И «РАЦИОНАЛЬНАЯ СТРУКТУРА». ФОРМИРОВАНИЕ КОМПЛЕКТА ВЫХОДНЫХ ДОКУМЕНТОВ БЛОКА «ЭКОЛОГИЯ». СОЗДАНИЕ ВЗАИМОСВЯЗИ С АРМ «ЭКОНОМИКА» В ЧАСТИ ПЕРЕДАЧИ ИНФОРМАЦИИ ИЗ БЛОКА «РАЦИОНАЛЬНАЯ СТРУКТУРА»');
  const templateSectPr = templateBody.match(/<w:sectPr\b[\s\S]*?<\/w:sectPr>/)?.[0];
  if (!templateSectPr) throw new Error('В образце не найдены параметры раздела страницы.');
  let reportBody = generatedBody.slice(reportStart, generatedSection);
  reportBody = await importGeneratedImages(generatedZip, templateZip, reportBody);
  const mergedBody = `${cover}${reportBody}${templateSectPr}`;
  const mergedDocument = templateDocument.replace(/<w:body\b[^>]*>[\s\S]*?<\/w:body>/, `<w:body>${mergedBody}</w:body>`);
  templateZip.file('word/document.xml', mergedDocument);
  const templateStyles = await templateZip.file('word/styles.xml').async('string');
  const generatedStyles = await generatedZip.file('word/styles.xml').async('string');
  templateZip.file('word/styles.xml', mergeStyles(templateStyles, generatedStyles));
  templateZip.file('word/numbering.xml', await generatedZip.file('word/numbering.xml').async('string'));
  const buffer = await templateZip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' });
  fs.writeFileSync(output, buffer);
  console.log(`Создан документ по образцу первого этапа: ${output}`);
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
