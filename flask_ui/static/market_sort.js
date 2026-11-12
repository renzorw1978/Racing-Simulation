/* Sorting uses only the grades and stars shown to the player. */
(function (root) {
    const grades = ['F', 'D-', 'D', 'D+', 'C-', 'C', 'C+', 'B-', 'B', 'B+', 'A-', 'A', 'A+'];
    function value(row, key, years) {
        if (key.startsWith('grade:')) {
            const grade = grades.indexOf(row.grades[key.slice(6)]);
            return grade < 0 ? null : grade;
        }
        if (key === 'overall') return [...row.stars].filter(c => c === '★').length;
        if (key === 'chance') return row.signed ? null : row.quotes[String(years)].offers['100'].chance;
        if (key === 'potential') return '?';
        return row[key];
    }
    function compare(a, b, key, descending, years) {
        const av = value(a, key, years), bv = value(b, key, years);
        if (av == null || bv == null) return av == null && bv == null ? a.name.localeCompare(b.name) : av == null ? 1 : -1;
        const result = typeof av === 'number' ? av - bv : String(av).localeCompare(String(bv));
        return result ? result * (descending ? -1 : 1) : a.name.localeCompare(b.name);
    }
    const api = {compare, value};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.MarketSort = api;
})(globalThis);
