'use strict';

const assert = require('node:assert/strict');
const test = require('node:test');

const frontend = require('../../app/static/js/main.js');

function educationalVideo(id, percentage, educational, analyzed, overrides = {}) {
    const score = percentage / 100;
    const individualResults = Array.from({length: analyzed}, (_, index) => ({
        index,
        text: `Frase ${index}.`,
        start: index * 5,
        end: index * 5 + 1,
        region: 'start',
        predicted_id: index < educational ? 1 : 0,
        predicted_label: index < educational ? 'Educacional' : 'Não educacional',
        educational_class_score: score,
    }));
    return {
        id,
        title: `Vídeo ${id}`,
        final_score: percentage / 100,
        filter_results: {
            Educacional: {
                status: 'ok',
                educational_score_percentage: percentage,
                educational_score: score,
                educational_label_ratio: educational / analyzed,
                educational_sentences: educational,
                non_educational_sentences: analyzed - educational,
                analyzed_sentences: analyzed,
                available_sentences: analyzed,
                sampling_strategy: 'all',
                contributing_regions: 1,
                selected_region_counts: {start: analyzed, middle: 0, end: 0},
                regional_scores: {
                    start: {
                        status: 'ok',
                        analyzed_sentences: analyzed,
                        score,
                        score_percentage: percentage,
                    },
                    middle: {
                        status: 'no_sentences',
                        analyzed_sentences: 0,
                        score: null,
                        score_percentage: null,
                    },
                    end: {
                        status: 'no_sentences',
                        analyzed_sentences: 0,
                        score: null,
                        score_percentage: null,
                    },
                },
                individual_results: individualResults,
                ...overrides,
            },
        },
    };
}

function unavailableVideo(id, status, finalScore = null) {
    return {
        id,
        title: `Vídeo ${id}`,
        final_score: finalScore,
        filter_results: {
            Educacional: {
                status,
                educational_score_percentage: null,
                educational_score: null,
                educational_label_ratio: null,
                educational_sentences: 0,
                non_educational_sentences: 0,
                analyzed_sentences: 0,
                available_sentences: 0,
                sampling_strategy: 'stratified',
            },
        },
    };
}

test('buildEducationalWeights always sends one explicitly positive weight', () => {
    assert.deepEqual(frontend.buildEducationalWeights(), {
        Educacional: {weight: 1.0},
    });
});

test('structured model scores remain separate from predicted-label counts', () => {
    const cases = [
        [80, 24, 30, '80%', '24 de 30 frases receberam o rótulo Educacional.'],
        [20, 6, 30, '20%', '6 de 30 frases receberam o rótulo Educacional.'],
        [0, 0, 10, '0%', '0 de 10 frases receberam o rótulo Educacional.'],
        [100, 10, 10, '100%', '10 de 10 frases receberam o rótulo Educacional.'],
    ];

    for (const [percentage, educational, analyzed, percentageText, countText] of cases) {
        const presentation = frontend.getEducationalPresentation(
            educationalVideo(String(percentage), percentage, educational, analyzed),
        );

        assert.equal(presentation.available, true);
        assert.equal(presentation.percentage, percentage);
        assert.equal(presentation.percentageText, percentageText);
        assert.equal(presentation.badgeText, `Educacional: ${percentageText}`);
        assert.equal(presentation.countText, countText);
        assert.equal(
            presentation.summary,
            `Score educacional: ${percentageText}`,
        );
    }
});

test('stratified presentation reports analyzed and available sentence counts', () => {
    const video = educationalVideo('stratified', 80, 8, 9, {
        available_sentences: 48,
        sampling_strategy: 'stratified',
    });

    const presentation = frontend.getEducationalPresentation(video);

    assert.equal(
        presentation.strategyText,
        'Amostragem estratificada: 9 de 48 frases válidas.',
    );
    assert.match(presentation.scopeNote, /frases analisadas/);
    assert.match(presentation.scopeNote, /vídeo completo/);
    assert.match(presentation.scopeNote, /não são apresentadas como probabilidades calibradas/);
    assert.match(presentation.scopeNote, /faixas de cor são heurísticas visuais/);
});

test('visual bands use the exact 50 and 75 percent boundaries', () => {
    const cases = [
        [49.99, 'low'],
        [50, 'medium'],
        [74.99, 'medium'],
        [75, 'high'],
    ];

    for (const [percentage, expectedBand] of cases) {
        const presentation = frontend.getEducationalPresentation(
            educationalVideo(String(percentage), percentage, 1, 2),
        );
        assert.equal(presentation.visualBand, expectedBand);
    }
});

test('all presentation explicitly reports that every valid sentence was analyzed', () => {
    const presentation = frontend.getEducationalPresentation(
        educationalVideo('all', 20, 2, 10),
    );

    assert.equal(
        presentation.strategyText,
        'Todas as 10 frases válidas foram analisadas.',
    );
});

test('unavailable statuses have controlled messages and never expose a percentage', () => {
    const messages = {
        no_transcript: 'Transcrição indisponível',
        no_valid_sentences: 'Nenhuma frase analisável encontrada',
        unsupported_language: 'Idioma da transcrição não suportado',
        request_error: 'Não foi possível obter a transcrição',
        model_error: 'Não foi possível concluir a análise educacional',
    };

    for (const [status, message] of Object.entries(messages)) {
        const presentation = frontend.getEducationalPresentation(
            unavailableVideo(status, status),
        );

        assert.equal(presentation.available, false);
        assert.equal(presentation.percentage, null);
        assert.equal(presentation.percentageText, '');
        assert.equal(presentation.badgeText, '');
        assert.equal(presentation.summary, message);
        assert.doesNotMatch(presentation.summary, /NaN|undefined/);
    }
});

test('missing structured result never falls back to final_score', () => {
    const presentation = frontend.getEducationalPresentation({
        id: 'legacy',
        title: 'Legado',
        final_score: 0.99,
        filter_scores: {Educacional: 0.99},
    });

    assert.equal(presentation.available, false);
    assert.equal(presentation.percentage, null);
    assert.equal(presentation.summary, 'Análise educacional indisponível');
});

test('malformed ok result is unavailable instead of rendering invented values', () => {
    const presentation = frontend.getEducationalPresentation({
        id: 'malformed',
        title: 'Malformado',
        final_score: 0.8,
        filter_results: {Educacional: {status: 'ok'}},
    });

    assert.equal(presentation.available, false);
    assert.equal(presentation.percentageText, '');
    assert.equal(presentation.countText, '');
});

test('sampling metadata must be complete and internally consistent', () => {
    const malformedCases = [
        educationalVideo('missing-available', 80, 8, 10, {
            available_sentences: undefined,
            sampling_strategy: 'stratified',
        }),
        educationalVideo('unknown-strategy', 80, 8, 10, {
            sampling_strategy: 'unknown',
        }),
        educationalVideo('all-mismatch', 80, 8, 10, {
            available_sentences: 12,
            sampling_strategy: 'all',
        }),
        educationalVideo('stratified-underflow', 80, 8, 10, {
            available_sentences: 9,
            sampling_strategy: 'stratified',
        }),
    ];

    for (const video of malformedCases) {
        const presentation = frontend.getEducationalPresentation(video);
        assert.equal(presentation.available, false);
        assert.equal(presentation.badgeText, '');
        assert.equal(presentation.strategyText, '');
    }
});

test('notifications expose validation and request failures to assistive technology', () => {
    const created = [];
    const documentRef = {
        body: {appendChild(node) { created.push(node); }},
        createElement() {
            const attributes = new Map();
            return {
                classList: {add() {}, remove() {}},
                setAttribute(name, value) { attributes.set(name, String(value)); },
                getAttribute(name) { return attributes.get(name); },
                remove() {},
                textContent: '',
            };
        },
    };

    frontend.utils.showNotification('Falha simulada', 'error', documentRef);

    assert.equal(created.length, 1);
    assert.equal(created[0].getAttribute('role'), 'alert');
    assert.equal(created[0].getAttribute('aria-live'), 'assertive');
    assert.equal(created[0].getAttribute('aria-atomic'), 'true');
});

test('card presentation shows compact valid zero and no invented unavailable badge', () => {
    class FakeClassList {
        constructor() {
            this.values = new Set();
        }

        toggle(name, force) {
            if (force) {
                this.values.add(name);
            } else {
                this.values.delete(name);
            }
        }

        contains(name) {
            return this.values.has(name);
        }
    }

    class FakeNode {
        constructor() {
            this.textContent = '';
            this.classList = new FakeClassList();
            this.dataset = {};
            this.attributes = new Map();
            this.listeners = new Map();
        }

        setAttribute(name, value) {
            this.attributes.set(name, String(value));
        }

        getAttribute(name) {
            return this.attributes.get(name);
        }

        addEventListener(name, listener) {
            this.listeners.set(name, listener);
        }

        click() {
            this.listeners.get('click')?.();
        }
    }

    const selectors = [
        '.educational-badge',
        '.educational-unavailable-message',
        '.analysis-toggle',
        '.analysis-details',
        '.educational-global-score',
        '.educational-counts',
        '.educational-strategy',
        '.educational-region-scores',
        '.educational-sentences',
        '.educational-method-note',
        '.educational-scope-note',
    ];
    const nodes = Object.fromEntries(
        selectors.map((selector) => [
            selector,
            new FakeNode(),
        ]),
    );
    const root = {querySelector: (selector) => nodes[selector]};

    frontend.applyEducationalPresentation(
        root,
        frontend.getEducationalPresentation(educationalVideo('zero', 0, 0, 10)),
    );
    assert.equal(nodes['.educational-badge'].textContent, 'Educacional: 0%');
    assert.equal(
        nodes['.educational-counts'].textContent,
        '0 de 10 frases receberam o rótulo Educacional.',
    );
    assert.equal(nodes['.educational-badge'].classList.contains('score-band-low'), true);
    assert.equal(nodes['.educational-badge'].classList.contains('hidden'), false);
    assert.equal(nodes['.analysis-toggle'].classList.contains('hidden'), false);
    assert.equal(nodes['.educational-unavailable-message'].classList.contains('hidden'), true);

    frontend.applyEducationalPresentation(
        root,
        frontend.getEducationalPresentation(
            unavailableVideo('no-transcript', 'no_transcript'),
        ),
    );
    assert.equal(nodes['.educational-badge'].textContent, '');
    assert.equal(nodes['.educational-badge'].classList.contains('hidden'), true);
    assert.equal(
        nodes['.educational-unavailable-message'].textContent,
        'Transcrição indisponível',
    );
    assert.equal(nodes['.educational-unavailable-message'].classList.contains('hidden'), false);
    assert.equal(nodes['.analysis-toggle'].classList.contains('hidden'), true);
    assert.equal(nodes['.analysis-details'].classList.contains('hidden'), true);
});

test('transcript text is assigned as text content and is not interpreted as HTML', () => {
    const maliciousText = '<img src=x onerror="globalThis.compromised=true">';
    const nodes = new Map();
    const selectors = [
        '.educational-badge',
        '.educational-unavailable-message',
        '.analysis-toggle',
        '.analysis-details',
        '.educational-global-score',
        '.educational-counts',
        '.educational-strategy',
        '.educational-region-scores',
        '.educational-sentences',
        '.educational-method-note',
        '.educational-scope-note',
    ];
    for (const selector of selectors) {
        const classes = new Set();
        nodes.set(selector, {
            textContent: '',
            dataset: {},
            attributes: new Map(),
            classList: {
                toggle(name, force) {
                    if (force) classes.add(name);
                    else classes.delete(name);
                },
            },
            setAttribute(name, value) { this.attributes.set(name, String(value)); },
            getAttribute(name) { return this.attributes.get(name); },
            addEventListener() {},
        });
    }
    const video = educationalVideo('unsafe-text', 73, 1, 1, {
        individual_results: [{
            index: 0,
            text: maliciousText,
            start: 1,
            end: 2,
            region: 'start',
            predicted_id: 1,
            predicted_label: 'Educacional',
            educational_class_score: 0.73,
        }],
    });

    frontend.applyEducationalPresentation(
        {querySelector: (selector) => nodes.get(selector)},
        frontend.getEducationalPresentation(video),
    );

    assert.match(nodes.get('.educational-sentences').textContent, /<img src=x/);
    assert.equal(globalThis.compromised, undefined);
});

test('analysis toggle opens and closes details with accessible state', () => {
    const classes = new Set(['hidden']);
    const panel = {
        classList: {
            toggle(name, force) {
                if (force) classes.add(name);
                else classes.delete(name);
            },
        },
    };
    const attributes = new Map();
    const listeners = new Map();
    const button = {
        textContent: '',
        dataset: {},
        setAttribute(name, value) {
            attributes.set(name, String(value));
        },
        getAttribute(name) {
            return attributes.get(name);
        },
        addEventListener(name, listener) {
            listeners.set(name, listener);
        },
        click() {
            listeners.get('click')();
        },
    };

    frontend.bindAnalysisToggle(button, panel);
    assert.equal(button.getAttribute('aria-expanded'), 'false');
    assert.equal(button.textContent, 'Ver análise');
    assert.equal(classes.has('hidden'), true);

    button.click();
    assert.equal(button.getAttribute('aria-expanded'), 'true');
    assert.equal(button.textContent, 'Ocultar análise');
    assert.equal(classes.has('hidden'), false);

    button.click();
    assert.equal(button.getAttribute('aria-expanded'), 'false');
    assert.equal(button.textContent, 'Ver análise');
    assert.equal(classes.has('hidden'), true);
});

test('available videos sort by structured percentage and unavailable videos stay last', () => {
    const videos = [
        unavailableVideo('no-transcript', 'no_transcript'),
        educationalVideo('zero', 0, 0, 10),
        educationalVideo('eighty', 80, 8, 10),
        unavailableVideo('model-error', 'model_error', 1),
        educationalVideo('hundred', 100, 10, 10),
        educationalVideo('twenty', 20, 2, 10),
    ];

    const sorted = frontend.sortVideosByEducationalResult(videos);

    assert.deepEqual(
        sorted.map((video) => video.id),
        ['hundred', 'eighty', 'twenty', 'zero', 'no-transcript', 'model-error'],
    );
});

test('performSearch suppresses a second request while the first one is active', async () => {
    let releaseRequest;
    let requestCalls = 0;
    const pendingResponse = new Promise((resolve) => {
        releaseRequest = () => resolve({videos: []});
    });
    const context = {
        searchInput: {value: 'alfabeto'},
        isSearching: false,
        showLoading() {},
        hideLoading() {},
        displayResults() {},
        displayEvidenceExportStatus() {},
        requestVideos: async (query, weights) => {
            requestCalls += 1;
            assert.equal(query, 'alfabeto');
            assert.deepEqual(weights, {Educacional: {weight: 1.0}});
            return pendingResponse;
        },
    };

    const first = frontend.SearchManager.prototype.performSearch.call(context);
    const second = frontend.SearchManager.prototype.performSearch.call(context);
    assert.equal(requestCalls, 1);

    releaseRequest();
    await Promise.all([first, second]);
    assert.equal(context.isSearching, false);
});

test('showLoading cancels a pending hide from the previous search', () => {
    const originalSetTimeout = global.setTimeout;
    const originalClearTimeout = global.clearTimeout;
    let scheduledCallback;
    let clearedHandle;
    global.setTimeout = (callback) => {
        scheduledCallback = callback;
        return 42;
    };
    global.clearTimeout = (handle) => {
        clearedHandle = handle;
        scheduledCallback = undefined;
    };

    const classes = new Set(['flex', 'show']);
    const context = {
        loadingHideTimeout: null,
        loadingOverlay: {
            classList: {
                add(...names) { names.forEach((name) => classes.add(name)); },
                remove(...names) { names.forEach((name) => classes.delete(name)); },
            },
        },
        loadingSpinner: {classList: {add() {}, remove() {}}},
        searchButton: {disabled: false},
    };

    try {
        frontend.SearchManager.prototype.hideLoading.call(context);
        assert.equal(context.loadingHideTimeout, 42);
        frontend.SearchManager.prototype.showLoading.call(context);

        assert.equal(clearedHandle, 42);
        assert.equal(context.loadingHideTimeout, null);
        assert.equal(scheduledCallback, undefined);
        assert.equal(classes.has('hidden'), false);
        assert.equal(classes.has('show'), true);
    } finally {
        global.setTimeout = originalSetTimeout;
        global.clearTimeout = originalClearTimeout;
    }
});

test('initializeSearchApp creates SearchManager only once', () => {
    let creations = 0;
    const fakeDocument = {};
    const factory = () => {
        creations += 1;
        return {instance: creations};
    };

    const first = frontend.initializeSearchApp(fakeDocument, factory);
    const second = frontend.initializeSearchApp(fakeDocument, factory);

    assert.strictEqual(second, first);
    assert.equal(creations, 1);
});

test('local request sends explicit source mode and exposes missing query error', async () => {
    let requestUrl;
    await frontend.defaultRequestVideos('consulta', {Educacional: {weight: 1}},
        {mode: 'local'}, async (url) => {
            requestUrl = url;
            return {ok: true, json: async () => ({videos: []})};
        });
    assert.equal(new URLSearchParams(requestUrl.split('?')[1]).get('mode'), 'local');
    await assert.rejects(frontend.defaultRequestVideos('ausente', {}, {mode: 'local'},
        async () => ({ok: false, status: 404, json: async () => ({detail: 'Consulta não cadastrada no corpus local'})})),
        /Consulta não cadastrada/);
});

test('local display shows original-position subset even when other scores are higher', () => {
    const shown = [];
    const context = {
        videoGrid: {innerHTML: '', appendChild: (fragment) => shown.push(fragment.id)},
        resultsSection: {classList: {remove() {}}},
        videoTemplate: {content: {cloneNode: () => ({})}},
        populateVideoCard: (fragment, video) => { fragment.id = video.id; },
    };
    const videos = [educationalVideo('outside', 99, 1, 1),
        educationalVideo('first', 10, 1, 1), educationalVideo('second', 50, 1, 1)];
    frontend.SearchManager.prototype.displayResults.call(context, videos, ['second', 'first']);
    assert.deepEqual(shown, ['second', 'first']);
});

test('untimed local transcript identifies temporal limitation without a score', () => {
    const video = unavailableVideo('untimed', 'no_transcript');
    video.transcript_status = 'timestamps_unavailable';
    const presentation = frontend.getEducationalPresentation(video);
    assert.equal(presentation.available, false);
    assert.equal(presentation.percentage, null);
    assert.match(presentation.summary, /timestamps confiáveis/);
});
