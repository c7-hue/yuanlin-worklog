'use strict';
// Reuse the company's existing Word template and client-side DOCX generator.
const DAY = 86400000;
const iso = date => new Date(date).toISOString().slice(0, 10);
const add = (value, days) => iso(Date.parse(value) + days * DAY);
const cn = (value, year = true) =>
    (year ? value.slice(0, 4) + '年' : '') +
    Number(value.slice(5, 7)) + '月' + Number(value.slice(8, 10)) + '日';
const days = ['周一', '周二', '周三', '周四', '周五'];
const states = ['未设置', '已完成', '部分完成', '未完成', '调整计划'];
const esc = value => String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');

const wordDataElement = document.getElementById('weekly-word-data');
const wordRows = wordDataElement ? JSON.parse(wordDataElement.textContent) : [];
const wordRowsByMember = new Map(wordRows.map(row => [String(row.member_id), row]));

document.querySelectorAll('[data-export-weekly-word]').forEach(button => {
    button.addEventListener('click', () => {
        const row = wordRowsByMember.get(button.dataset.exportWeeklyWord);
        if (!row) return;
        downloadWord(row.data, row.start, row.name);
    });
});
