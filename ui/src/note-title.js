const titleLimit = 20;
const graphemes = new Intl.Segmenter('ko', { granularity: 'grapheme' });

const heading = /^\s{0,3}(?:#{1,6}\s+(.+?)\s*#*|\*\*(.+?)\*\*|__(.+?)__)\s*$/u;
const genericHeading = /^(?:제목|서론|요약|핵심\s*(?:내용|요약|정리|근거)|(?:문제|문항)\s*(?:요약|정리|풀이)?|풀이\s*(?:과정|순서|방법)?|해설|정답|최종\s*답|결론|설명|참고|질문)(?:[은는이가을를]|입니다)?$/u;
const genericIntro = /^(?:(?:좋아요|알겠습니다|네)(?:[.!,: ]|$)|(?:주어진|제시된|첨부한)\s*(?:문제|문항|조건|문서)(?:을|를|에|의)?\s*(?:바탕으로|따라|정리하면|기준으로)|(?:문제|풀이)(?:를|는)?\s*(?:다음과|진행하))/u;

function lines(content) {
  return content.normalize('NFC')
    .replace(/^[ \t]*(`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^[ \t]*\1[ \t]*$|(?![\s\S]))/gmu, '')
    .replace(/\$\$[\s\S]*?(?:\$\$|$)|\\\[[\s\S]*?(?:\\\]|$)/gu, '')
    .split(/\r?\n/u);
}

function clean(line) {
  return line
    .replace(/^\s*(?:(?:>\s*)+|#{1,6}\s+|(?:[-+*]|\d+[.)])\s+)/u, '')
    .replace(/!?\[([^\]\n]*)\]\([^)]*\)/gu, '$1')
    .replace(/\[(?:\d+|문단\s*\d+)\]/gu, '')
    .replace(/\\\([^\n]*?\\\)|(?<!\\)\$[^$\n]+\$/gu, ' ')
    .replace(/\\\([^\n]*$|(?<!\\)\$(?=\\[a-z]|[a-z]\d*[_^={])[^$\n]*$/iu, '')
    .replace(/\\[a-zA-Z]+(?:\{[^{}]*\})*/gu, ' ')
    .replace(/[`*~]|__|<[^>]+>/gu, '')
    .replace(/\s+/gu, ' ')
    .replace(/^[\s\p{P}]+|[\s\p{P}]+$/gu, '');
}

function useful(title) {
  return /\p{L}/u.test(title) && !genericHeading.test(title) && !genericIntro.test(title);
}

function questionTopic(question) {
  if (/^(?:(?:아니|그러면|그럼)\s*[,，]?\s*)?(?:왜\s*(?:그래|그런)|그[게건]|이[게건]|이어서|계속\s|자세히\s|더\s*자세히|풀이\s*과정(?:을|도)?\s)/u.test(question.trim())) {
    return '';
  }
  return clean(question).replace(
    /\s*(?:에\s*대해(?:서)?\s*)?(?:(?:다시|더|쉽게|자세히|한\s*번)\s*)*(?:풀어|설명해|알려|정리해|비교해|요약해|계산해|증명해|보여)\s*(?:줘(?:요)?|주세요|줄래(?:요)?|주실래요)$/u, '',
  ).replace(/(?:이란|란|은|는|이|가)\s*(?:뭐야|뭔가요|무엇인가요)$/u, '')
    .replace(/(풀이|설명|차이|뜻|의미)[을를은는]$/u, '$1').trim();
}

function compact(title) {
  const units = [...graphemes.segment(title)];
  if (units.length <= titleLimit) return title;
  const prefix = title.slice(0, units[titleLimit - 1].index).trimEnd();
  const boundary = prefix.lastIndexOf(' ');
  return `${(boundary >= prefix.length - 5 ? prefix.slice(0, boundary) : prefix).trimEnd()}…`;
}

export function noteTitle(content, question = '') {
  const source = lines(content);
  for (const line of source) {
    const match = heading.exec(line);
    if (!match) continue;
    const title = match[1] ?? match[2] ?? match[3];
    if (/^\d+[.)]\s/u.test(title)) continue;
    const label = clean(title);
    if (useful(label)) return compact(label);
  }
  const topic = questionTopic(question);
  if (useful(topic)) return compact(topic);
  const excerpt = source.map(clean).find(useful);
  return excerpt ? compact(excerpt) : '제목 없는 노트';
}
