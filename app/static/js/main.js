'use strict';

const EDUCATIONAL_FILTER_WEIGHTS = Object.freeze({
    Educacional: Object.freeze({weight: 1.0}),
});

const EDUCATIONAL_STATUS_MESSAGES = Object.freeze({
    no_transcript: 'Transcrição indisponível',
    no_valid_sentences: 'Nenhuma frase analisável encontrada',
    unsupported_language: 'Idioma da transcrição não suportado',
    request_error: 'Não foi possível obter a transcrição',
    model_error: 'Não foi possível concluir a análise educacional',
    timestamps_unavailable: 'Transcrição local sem timestamps confiáveis; análise temporal indisponível',
});

const EDUCATIONAL_SCOPE_NOTE =
    'O score considera somente a amostra de frases analisadas, não o vídeo completo. '
    + 'As pontuações softmax do modelo não são apresentadas como probabilidades calibradas. '
    + 'As faixas de cor são heurísticas visuais, não classes supervisionadas validadas do vídeo.';

const searchManagers = new WeakMap();

const utils = {
    formatNumber: (value) => {
        const number = Number(value);
        if (!Number.isFinite(number)) {
            return 'indisponíveis';
        }
        if (number >= 1000000) {
            return `${(number / 1000000).toFixed(1)}M`;
        }
        if (number >= 1000) {
            return `${(number / 1000).toFixed(1)}K`;
        }
        return number.toString();
    },

    formatDuration: (duration) => {
        if (typeof duration !== 'string') {
            return '--:--';
        }
        const match = duration.match(/PT(\d+H)?(\d+M)?(\d+S)?/);
        if (!match) {
            return '--:--';
        }

        const hours = (match[1] || '').replace('H', '') || '0';
        const minutes = (match[2] || '').replace('M', '') || '0';
        const seconds = (match[3] || '').replace('S', '') || '0';

        if (hours !== '0') {
            return `${hours}:${minutes.padStart(2, '0')}:${seconds.padStart(2, '0')}`;
        }
        return `${minutes}:${seconds.padStart(2, '0')}`;
    },

    showNotification: (message, type = 'info', documentRef = globalThis.document) => {
        if (!documentRef?.body) {
            return;
        }
        const notification = documentRef.createElement('div');
        notification.className = `notification ${type} animate-slide-in`;
        notification.textContent = message;
        const isUrgent = type === 'error' || type === 'warning';
        notification.setAttribute('role', isUrgent ? 'alert' : 'status');
        notification.setAttribute('aria-live', isUrgent ? 'assertive' : 'polite');
        notification.setAttribute('aria-atomic', 'true');
        documentRef.body.appendChild(notification);
        setTimeout(() => notification.classList.add('show'), 100);
        setTimeout(() => {
            notification.classList.remove('show');
            setTimeout(() => notification.remove(), 300);
        }, 3000);
    },
};

function buildEducationalWeights() {
    return {
        Educacional: {weight: EDUCATIONAL_FILTER_WEIGHTS.Educacional.weight},
    };
}

function isNonNegativeInteger(value) {
    return Number.isInteger(value) && value >= 0;
}

function isFiniteScore(value) {
    return typeof value === 'number'
        && Number.isFinite(value)
        && value >= 0
        && value <= 1;
}

function formatPercentage(value) {
    const rounded = Math.round(value * 100) / 100;
    return `${rounded.toLocaleString('pt-BR', {maximumFractionDigits: 2})}%`;
}

function formatTimestamp(value) {
    const totalSeconds = Math.max(0, Math.floor(value));
    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    if (hours > 0) {
        return `${hours}:${minutes.toString().padStart(2, '0')}:${seconds.toString().padStart(2, '0')}`;
    }
    return `${minutes}:${seconds.toString().padStart(2, '0')}`;
}

function visualBandFor(percentage) {
    if (percentage < 50) return 'low';
    if (percentage < 75) return 'medium';
    return 'high';
}

function unavailablePresentation(status = 'unavailable') {
    return {
        status,
        available: false,
        percentage: null,
        percentageText: '',
        badgeText: '',
        summary:
            EDUCATIONAL_STATUS_MESSAGES[status]
            || 'Análise educacional indisponível',
        countText: '',
        strategyText: '',
        globalScoreText: '',
        regionText: '',
        sentenceText: '',
        methodNote: '',
        scopeNote: '',
        visualBand: null,
    };
}

function getEducationalPresentation(video) {
    const result = video?.filter_results?.Educacional;
    if (!result || typeof result !== 'object') {
        return unavailablePresentation();
    }

    if (result.status !== 'ok') {
        if (video?.transcript_status === 'timestamps_unavailable') {
            return unavailablePresentation('timestamps_unavailable');
        }
        return unavailablePresentation(result.status);
    }

    const percentage = result.educational_score_percentage;
    const score = result.educational_score;
    const analyzed = result.analyzed_sentences;
    const educational = result.educational_sentences;
    const nonEducational = result.non_educational_sentences;
    const available = result.available_sentences;

    const validPercentage =
        typeof percentage === 'number'
        && Number.isFinite(percentage)
        && percentage >= 0
        && percentage <= 100;
    const validScore = isFiniteScore(score)
        && Math.abs((score * 100) - percentage) < 1e-6;
    const validCounts =
        isNonNegativeInteger(educational)
        && isNonNegativeInteger(nonEducational)
        && Number.isInteger(analyzed)
        && analyzed > 0
        && educational + nonEducational === analyzed;
    const validStrategy =
        result.sampling_strategy === 'all'
        || result.sampling_strategy === 'stratified';
    const validAvailable =
        isNonNegativeInteger(available)
        && (
            (result.sampling_strategy === 'all' && available === analyzed)
            || (
                result.sampling_strategy === 'stratified'
                && available >= analyzed
            )
        );

    const regionLabels = {start: 'Início', middle: 'Meio', end: 'Fim'};
    const regionalScores = result.regional_scores;
    const selectedRegionCounts = result.selected_region_counts;
    let regionalAnalyzed = 0;
    let contributingRegions = 0;
    const regionLines = [];
    let validRegions = regionalScores && typeof regionalScores === 'object'
        && selectedRegionCounts && typeof selectedRegionCounts === 'object';
    for (const region of Object.keys(regionLabels)) {
        const regional = regionalScores?.[region];
        const selectedCount = selectedRegionCounts?.[region];
        if (!regional || !isNonNegativeInteger(selectedCount)) {
            validRegions = false;
            continue;
        }
        if (regional.status === 'no_sentences') {
            if (
                regional.analyzed_sentences !== 0
                || selectedCount !== 0
                || regional.score !== null
                || regional.score_percentage !== null
            ) {
                validRegions = false;
            }
            regionLines.push(`${regionLabels[region]}: nenhuma frase analisada.`);
            continue;
        }
        const regionalPercentage = regional.score_percentage;
        if (
            regional.status !== 'ok'
            || !Number.isInteger(regional.analyzed_sentences)
            || regional.analyzed_sentences <= 0
            || regional.analyzed_sentences !== selectedCount
            || !isFiniteScore(regional.score)
            || typeof regionalPercentage !== 'number'
            || !Number.isFinite(regionalPercentage)
            || Math.abs((regional.score * 100) - regionalPercentage) >= 1e-6
        ) {
            validRegions = false;
            continue;
        }
        regionalAnalyzed += regional.analyzed_sentences;
        contributingRegions += 1;
        regionLines.push(
            `${regionLabels[region]}: ${formatPercentage(regionalPercentage)} `
            + `(${regional.analyzed_sentences} frase${regional.analyzed_sentences === 1 ? '' : 's'}).`,
        );
    }
    validRegions = validRegions
        && regionalAnalyzed === analyzed
        && result.contributing_regions === contributingRegions
        && contributingRegions > 0;

    const individualResults = result.individual_results;
    const validIndividuals = Array.isArray(individualResults)
        && individualResults.length === analyzed
        && individualResults.every((item) => (
            item
            && typeof item.text === 'string'
            && Object.hasOwn(regionLabels, item.region)
            && typeof item.start === 'number'
            && Number.isFinite(item.start)
            && typeof item.end === 'number'
            && Number.isFinite(item.end)
            && item.end >= item.start
            && (item.predicted_label === 'Educacional' || item.predicted_label === 'Não educacional')
            && isFiniteScore(item.educational_class_score)
        ));

    if (
        !validPercentage
        || !validScore
        || !validCounts
        || !validStrategy
        || !validAvailable
        || !validRegions
        || !validIndividuals
    ) {
        return unavailablePresentation('invalid_result');
    }

    const percentageText = formatPercentage(percentage);
    let strategyText = '';
    if (result.sampling_strategy === 'stratified') {
        strategyText =
            `Amostragem estratificada: ${analyzed} de ${available} frases válidas.`;
    } else if (result.sampling_strategy === 'all') {
        strategyText = `Todas as ${analyzed} frases válidas foram analisadas.`;
    }

    return {
        status: 'ok',
        available: true,
        percentage,
        percentageText,
        badgeText: `Educacional: ${percentageText}`,
        summary: `Score educacional: ${percentageText}`,
        countText:
            `${educational} de ${analyzed} frases receberam o rótulo Educacional.`,
        strategyText,
        globalScoreText: `Score educacional global: ${percentageText}.`,
        regionText: regionLines.join('\n'),
        sentenceText: individualResults.map((item) => (
            `[${regionLabels[item.region]} · ${formatTimestamp(item.start)}–${formatTimestamp(item.end)}] `
            + `${item.predicted_label} · score educacional `
            + `${formatPercentage(item.educational_class_score * 100)} — ${item.text}`
        )).join('\n'),
        methodNote:
            'Score global = média dos scores das regiões temporais disponíveis; '
            + 'cada score regional é a média das pontuações da classe Educacional nas frases da região.',
        scopeNote: EDUCATIONAL_SCOPE_NOTE,
        visualBand: visualBandFor(percentage),
    };
}

function sortVideosByEducationalResult(videos) {
    if (!Array.isArray(videos)) {
        return [];
    }

    return videos
        .map((video, index) => ({
            video,
            index,
            presentation: getEducationalPresentation(video),
        }))
        .sort((left, right) => {
            if (left.presentation.available !== right.presentation.available) {
                return left.presentation.available ? -1 : 1;
            }
            if (
                left.presentation.available
                && left.presentation.percentage !== right.presentation.percentage
            ) {
                return right.presentation.percentage - left.presentation.percentage;
            }
            return left.index - right.index;
        })
        .map(({video}) => video);
}

async function defaultRequestVideos(
    query,
    weights,
    optionsOrFetch = {},
    fetchImpl = globalThis.fetch,
) {
    const options = typeof optionsOrFetch === 'function' ? {} : optionsOrFetch;
    const effectiveFetch = typeof optionsOrFetch === 'function'
        ? optionsOrFetch
        : fetchImpl;
    if (typeof effectiveFetch !== 'function') {
        throw new Error('API de rede indisponível');
    }
    const params = new URLSearchParams({
        query,
        filter_weights: JSON.stringify(weights),
    });
    if (options?.mode === 'local') {
        params.set('mode', 'local');
    }
    if (options?.exportEvidence === true) {
        params.set('export_evidence', 'true');
    }
    const headers = {};
    if (
        options?.exportEvidence === true
        && typeof options.evidenceAccessToken === 'string'
        && options.evidenceAccessToken
    ) {
        headers['X-Evidence-Export-Token'] = options.evidenceAccessToken;
    }
    const response = await effectiveFetch(`/api/v1/videos/search/?${params}`, {headers});
    if (!response.ok) {
        if (options?.mode === 'local') {
            const problem = await response.json().catch(() => ({}));
            if (typeof problem.detail === 'string') {
                throw new Error(problem.detail);
            }
        }
        throw new Error(`HTTP ${response.status}`);
    }
    return response.json();
}

function setHidden(element, hidden) {
    if (!element) {
        return;
    }
    element.classList.toggle('hidden', hidden);
}

function setAnalysisDetailsExpanded(button, panel, expanded) {
    if (!button || !panel) {
        return;
    }
    button.setAttribute('aria-expanded', String(expanded));
    button.textContent = expanded ? 'Ocultar análise' : 'Ver análise';
    setHidden(panel, !expanded);
}

function bindAnalysisToggle(button, panel) {
    if (!button || !panel) {
        return;
    }
    setAnalysisDetailsExpanded(button, panel, false);
    if (button.dataset.analysisBound === 'true') {
        return;
    }
    button.addEventListener('click', () => {
        const expanded = button.getAttribute('aria-expanded') === 'true';
        setAnalysisDetailsExpanded(button, panel, !expanded);
    });
    button.dataset.analysisBound = 'true';
}

function applyEducationalPresentation(root, presentation) {
    const badge = root.querySelector('.educational-badge');
    const unavailable = root.querySelector('.educational-unavailable-message');
    const toggle = root.querySelector('.analysis-toggle');
    const details = root.querySelector('.analysis-details');
    const globalScore = root.querySelector('.educational-global-score');
    const counts = root.querySelector('.educational-counts');
    const strategy = root.querySelector('.educational-strategy');
    const regions = root.querySelector('.educational-region-scores');
    const sentences = root.querySelector('.educational-sentences');
    const method = root.querySelector('.educational-method-note');
    const scope = root.querySelector('.educational-scope-note');

    if (badge) {
        badge.textContent = presentation.badgeText;
        setHidden(badge, !presentation.available);
        for (const band of ['low', 'medium', 'high']) {
            badge.classList.toggle(
                `score-band-${band}`,
                presentation.available && presentation.visualBand === band,
            );
        }
    }
    if (unavailable) {
        unavailable.textContent = presentation.available ? '' : presentation.summary;
        setHidden(unavailable, presentation.available);
    }
    if (counts) {
        counts.textContent = presentation.countText;
        setHidden(counts, !presentation.countText);
    }
    if (globalScore) {
        globalScore.textContent = presentation.globalScoreText;
        setHidden(globalScore, !presentation.globalScoreText);
    }
    if (strategy) {
        strategy.textContent = presentation.strategyText;
        setHidden(strategy, !presentation.strategyText);
    }
    if (regions) {
        regions.textContent = presentation.regionText;
        setHidden(regions, !presentation.regionText);
    }
    if (sentences) {
        sentences.textContent = presentation.sentenceText;
        setHidden(sentences, !presentation.sentenceText);
    }
    if (method) {
        method.textContent = presentation.methodNote;
        setHidden(method, !presentation.methodNote);
    }
    if (scope) {
        scope.textContent = presentation.scopeNote;
        setHidden(scope, !presentation.scopeNote);
    }
    if (presentation.available) {
        setHidden(toggle, false);
        bindAnalysisToggle(toggle, details);
    } else {
        setHidden(toggle, true);
        setAnalysisDetailsExpanded(toggle, details, false);
    }
}

class SearchManager {
    constructor(options = {}) {
        this.document = options.documentRef || globalThis.document;
        this.requestVideos = options.requestVideos || defaultRequestVideos;
        this.searchInput = this.document?.getElementById('search-input');
        this.searchButton = this.document?.getElementById('search-button');
        this.executionMode = this.document?.getElementById('execution-mode');
        this.corpusQueries = this.document?.getElementById('corpus-queries');
        this.corpusSourceStatus = this.document?.getElementById('corpus-source-status');
        this.evidenceExportToggle = this.document?.getElementById('export-evidence-toggle');
        this.evidenceExportToken = this.document?.getElementById('export-evidence-token');
        this.evidenceExportStatus = this.document?.getElementById('evidence-export-status');
        this.resultsSection = this.document?.getElementById('results-section');
        this.videoGrid = this.document?.getElementById('video-grid');
        this.videoTemplate = this.document?.getElementById('video-card-template');
        this.loadingOverlay = this.document?.getElementById('loading-overlay');
        this.loadingSpinner = this.document?.querySelector('.loading-spinner');
        this.loadingHideTimeout = null;
        this.isSearching = false;
        this.initializeEventListeners();
    }

    initializeEventListeners() {
        this.executionMode?.addEventListener('change', () => {
            void this.updateSourceMode();
        });
        this.searchButton?.addEventListener('click', () => {
            void this.performSearch();
        });
        this.searchInput?.addEventListener('keydown', (event) => {
            if (event.key === 'Enter') {
                event.preventDefault();
                void this.performSearch();
            }
        });
    }

    async updateSourceMode() {
        if (this.corpusQueries) this.corpusQueries.replaceChildren();
        this.displaySourceStatus();
        this.resultsSection?.classList.add('hidden');
        if (this.executionMode?.value !== 'local') return;
        try {
            const response = await globalThis.fetch('/api/v1/videos/corpora/');
            if (!response.ok) throw new Error('Corpus inválido');
            const corpora = await response.json();
            // Ignora resposta de uma seleção anterior caso o usuário volte ao modo normal.
            if (this.executionMode?.value !== 'local') return;
            for (const corpus of corpora) {
                const option = this.document.createElement('option');
                option.value = corpus.query;
                this.corpusQueries?.appendChild(option);
            }
            if (this.corpusSourceStatus) {
                this.corpusSourceStatus.textContent = corpora.length
                    ? 'Demonstração local: escolha uma consulta cadastrada. Os scores serão calculados nesta execução.'
                    : 'Demonstração local: nenhum corpus cadastrado. Cadastre vídeos e transcrições antes da busca.';
            }
        } catch {
            if (this.executionMode?.value === 'local' && this.corpusSourceStatus) {
                this.corpusSourceStatus.textContent = 'Não foi possível listar os conjuntos locais. Verifique os manifestos.';
            }
        }
    }

    displaySourceStatus(source) {
        if (!this.corpusSourceStatus) return;
        if (source?.candidate_source === 'local') {
            const corpus = source.corpus || {};
            this.corpusSourceStatus.textContent =
                `Demonstração local — corpus ${corpus.corpus_id}, versão ${corpus.version}. `
                + 'Exibição dos três primeiros candidatos pela ordem de coleta, ordenados pelos scores calculados. '
                + 'Todos os candidatos são processados e incluídos na exportação.';
        } else {
            this.corpusSourceStatus.textContent = this.executionMode?.value === 'local'
                ? 'Demonstração local: consulta ao corpus, sem chamadas ao YouTube.'
                : 'Modo normal: busca no YouTube.';
        }
    }

    showLoading() {
        if (this.loadingHideTimeout !== null) {
            clearTimeout(this.loadingHideTimeout);
            this.loadingHideTimeout = null;
        }
        this.loadingOverlay?.classList.remove('hidden');
        this.loadingOverlay?.classList.add('flex', 'show');
        this.loadingSpinner?.classList.remove('hidden');
        if (this.searchButton) {
            this.searchButton.disabled = true;
        }
    }

    hideLoading() {
        this.loadingOverlay?.classList.remove('show');
        if (this.loadingOverlay) {
            if (this.loadingHideTimeout !== null) {
                clearTimeout(this.loadingHideTimeout);
            }
            this.loadingHideTimeout = setTimeout(() => {
                this.loadingOverlay.classList.add('hidden');
                this.loadingOverlay.classList.remove('flex');
                this.loadingHideTimeout = null;
            }, 300);
        }
        this.loadingSpinner?.classList.add('hidden');
        if (this.searchButton) {
            this.searchButton.disabled = false;
        }
    }

    async performSearch() {
        const query = this.searchInput?.value?.trim() || '';
        if (!query) {
            utils.showNotification(
                'Por favor, digite um termo de busca',
                'warning',
                this.document,
            );
            return;
        }
        if (this.isSearching) {
            return;
        }

        this.isSearching = true;
        if (this.executionMode) this.executionMode.disabled = true;
        this.showLoading();
        try {
            const data = await this.requestVideos(
                query,
                buildEducationalWeights(),
                {
                    mode: this.executionMode?.value || 'youtube',
                    exportEvidence: this.evidenceExportToggle?.checked === true,
                    evidenceAccessToken: this.evidenceExportToken?.value || '',
                },
            );
            this.displayResults(data?.videos, data?.display_order);
            this.displaySourceStatus?.(data?.source);
            this.displayEvidenceExportStatus(data?.evidence_export);
        } catch (error) {
            console.error('Falha na busca:', error);
            utils.showNotification(
                this.executionMode?.value === 'local'
                    ? `Busca local: ${error.message}` : 'Não foi possível buscar os vídeos',
                'error',
                this.document,
            );
        } finally {
            this.hideLoading();
            this.isSearching = false;
            if (this.executionMode) this.executionMode.disabled = false;
        }
    }

    displayEvidenceExportStatus(exportInfo) {
        if (!this.evidenceExportStatus) {
            return;
        }
        if (!exportInfo || typeof exportInfo !== 'object') {
            this.evidenceExportStatus.textContent = '';
            setHidden(this.evidenceExportStatus, true);
            return;
        }
        if (exportInfo.status === 'created' && typeof exportInfo.execution_id === 'string') {
            const filename = typeof exportInfo.filename === 'string'
                ? ` Arquivo: ${exportInfo.filename}.`
                : '';
            this.evidenceExportStatus.textContent =
                `Evidência exportada. ID da execução: ${exportInfo.execution_id}.${filename}`;
        } else if (exportInfo.status === 'disabled') {
            this.evidenceExportStatus.textContent =
                'A exportação de evidências está desabilitada neste ambiente.';
        } else if (exportInfo.status === 'unauthorized') {
            this.evidenceExportStatus.textContent =
                'O token de diagnóstico não autorizou a exportação desta pesquisa.';
        } else {
            this.evidenceExportStatus.textContent =
                'Não foi possível exportar as evidências desta pesquisa.';
        }
        setHidden(this.evidenceExportStatus, false);
    }

    displayResults(videos, displayOrder) {
        if (!this.videoGrid || !this.resultsSection || !this.videoTemplate) {
            return;
        }
        this.videoGrid.innerHTML = '';
        this.resultsSection.classList.remove('hidden');

        const selectedVideos = Array.isArray(displayOrder)
            ? (Array.isArray(videos) ? videos : []).filter((video) => displayOrder.includes(video?.id))
            : videos;
        const orderedVideos = sortVideosByEducationalResult(selectedVideos).filter(
            (video) => video && video.id && video.title,
        );
        if (orderedVideos.length === 0) {
            const noResults = this.document.createElement('div');
            noResults.className = 'col-span-full text-center text-gray-600 py-8';
            const title = this.document.createElement('p');
            title.className = 'text-xl';
            title.textContent = 'Nenhum vídeo encontrado';
            const guidance = this.document.createElement('p');
            guidance.className = 'mt-2';
            guidance.textContent = 'Tente uma busca diferente';
            noResults.append(title, guidance);
            this.videoGrid.appendChild(noResults);
            return;
        }

        for (const [index, video] of orderedVideos.entries()) {
            const fragment = this.videoTemplate.content.cloneNode(true);
            this.populateVideoCard(fragment, video, index);
            this.videoGrid.appendChild(fragment);
        }
    }

    populateVideoCard(fragment, video, index) {
        const card = fragment.querySelector('.video-card');
        const links = fragment.querySelectorAll('.video-link');
        const title = fragment.querySelector('.video-title');
        const thumbnail = fragment.querySelector('.video-thumbnail');
        const channel = fragment.querySelector('.video-channel');
        const views = fragment.querySelector('.video-views');
        const duration = fragment.querySelector('.video-duration');
        const toggle = fragment.querySelector('.analysis-toggle');
        const details = fragment.querySelector('.analysis-details');

        card.dataset.videoId = video.id;
        const videoUrl = `https://www.youtube.com/watch?v=${encodeURIComponent(video.id)}`;
        for (const link of links) {
            link.href = videoUrl;
        }
        const detailsId = `analysis-details-${index}`;
        details.id = detailsId;
        toggle.setAttribute('aria-controls', detailsId);
        title.textContent = video.title;
        thumbnail.src = video.candidate_source === 'local'
            ? '/static/img/logo.svg'
            : video.thumbnail || '/static/img/placeholder.jpg';
        thumbnail.alt = video.thumbnail
            ? `Miniatura de ${video.title}`
            : `Miniatura indisponível para ${video.title}`;
        channel.textContent = video.channel_title || 'Canal desconhecido';
        views.textContent = video.view_count === undefined
            ? 'Visualizações indisponíveis'
            : `${utils.formatNumber(video.view_count)} visualizações`;

        if (video.duration) {
            duration.textContent = utils.formatDuration(video.duration);
        } else if (
            typeof video.duration_seconds === 'number'
            && Number.isFinite(video.duration_seconds)
            && video.duration_seconds >= 0
        ) {
            const minutes = Math.floor(video.duration_seconds / 60);
            const seconds = Math.floor(video.duration_seconds % 60);
            duration.textContent = `${minutes}:${seconds.toString().padStart(2, '0')}`;
        } else {
            duration.textContent = '--:--';
        }

        applyEducationalPresentation(
            fragment,
            getEducationalPresentation(video),
        );
    }
}

function initializeSearchApp(documentRef = globalThis.document, factory) {
    if (!documentRef || (typeof documentRef !== 'object' && typeof documentRef !== 'function')) {
        return null;
    }
    const existing = searchManagers.get(documentRef);
    if (existing) {
        return existing;
    }
    const manager = factory
        ? factory({documentRef})
        : new SearchManager({documentRef});
    searchManagers.set(documentRef, manager);
    return manager;
}

const frontendApi = {
    EDUCATIONAL_SCOPE_NOTE,
    SearchManager,
    applyEducationalPresentation,
    bindAnalysisToggle,
    buildEducationalWeights,
    defaultRequestVideos,
    getEducationalPresentation,
    initializeSearchApp,
    sortVideosByEducationalResult,
    utils,
};

if (typeof module !== 'undefined' && module.exports) {
    module.exports = frontendApi;
}

if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
        document.addEventListener(
            'DOMContentLoaded',
            () => initializeSearchApp(document),
            {once: true},
        );
    } else {
        initializeSearchApp(document);
    }
}
