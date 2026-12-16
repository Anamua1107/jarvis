%% =====================================================================
%  PRACTICA: ANALISIS ESPECTRAL Y TELEMETRIA SISMICA
%  Fundacion Universitaria San Mateo - Procesamiento Digital (PDS)
%  Hackathon de Auditoria Espectral - Grupo X
%
%  Integrantes: <Nombre 1 (codigo)>, <Nombre 2 (codigo)>, ...
%
%  Requiere: MATLAB + Signal Processing Toolbox (fir1, pwelch, freqz,
%            hamming, blackmanharris, filtfilt).
%
%  USO
%    1) Modo SIMULADO (por defecto): genera una senal sismica sintetica
%       contaminada con red electrica (60 Hz y armonicas) y ruido.
%       Sirve para depurar el script sin hardware.
%    2) Modo DATOS REALES: ponga usar_datos_reales = true y edite la
%       seccion "CARGA DE DATOS REALES" con su archivo y su fs.
%
%  Salidas: figuras fig1..fig5 (PNG, 300 dpi) y resumen en consola.
% =====================================================================
clear; clc; close all;
rng(10);                          % semilla -> resultados reproducibles

%% ------------------- 0. PARAMETROS DEL EXPERIMENTO -------------------
usar_datos_reales = false;        % <-- cambiar a true con datos del aula

fs      = 500;                    % [Hz] frecuencia de muestreo (Fase 1)
N       = 4096;                   % puntos de la FFT (2048 o 4096)
T_obs   = 60;                     % [s] duracion de la captura simulada
f_red   = 60;                     % [Hz] red electrica
banda   = [2 30];                 % [Hz] banda util sismica (pasa-banda)
orden   = 400;                    % orden del FIR (par)
solap   = 0.5;                    % solapamiento de Welch (50 %)
outdir  = pwd;                    % carpeta de salida de figuras

%% ------------------- 1. ADQUISICION ---------------------------------
if ~usar_datos_reales
    % ---- Senal SIMULADA --------------------------------------------
    t = (0:1/fs:T_obs-1/fs).';
    f_sis = [4.0  9.0  14.5];     % [Hz] componentes sismicas (portadoras)
    a_sis = [1.0  0.7  0.4];      % amplitudes relativas
    sis = zeros(size(t));
    for i = 1:numel(f_sis)
        sis = sis + a_sis(i)*sin(2*pi*f_sis(i)*t + 2*pi*rand);
    end
    % Ruido electromagnetico del aula: 60 Hz + armonicas + banda ancha
    ruido_em = 1.2*sin(2*pi*60*t) + 0.6*sin(2*pi*120*t) + ...
               0.4*sin(2*pi*180*t) + 0.3*randn(size(t));
    x = sis + ruido_em;           % senal adquirida (cruda)
    x_ref_sis = sis;              % solo en simulacion: referencia limpia
else
    % ---- CARGA DE DATOS REALES -------------------------------------
    % Ejemplo (.csv de una columna):
    %   x = readmatrix('captura_aula.csv'); x = x(:,1);
    % Ejemplo (.mat con variable 'x' y 'fs'):
    %   S = load('captura_aula.mat'); x = S.x(:); fs = S.fs;
    error('Edite esta seccion con su archivo de datos y su fs.');
end

x = x(:) - mean(x);               % elimina componente DC
L = numel(x);
t = (0:L-1).'/fs;
assert(L >= N, 'La captura (%d muestras) es menor que N = %d.', L, N);

%% ------------------- 2. NYQUIST Y RESOLUCION ESPECTRAL ---------------
f_max_util = 200;                 % [Hz] mayor frecuencia de interes
                                  % (60 Hz y armonicas hasta 180 Hz)
fs_min     = 2*f_max_util;        % criterio de Nyquist-Shannon
df         = fs/N;                % resolucion espectral  df = fs/N
f_nyq      = fs/2;

fprintf('--- NYQUIST Y RESOLUCION -------------------------------\n');
fprintf('fs = %.1f Hz | fs minima (2*fmax) = %.1f Hz | Nyquist = %.1f Hz\n', ...
        fs, fs_min, f_nyq);
fprintf('N = %d  ->  df = fs/N = %.4f Hz\n', N, df);
if fs < fs_min
    warning('fs < 2*fmax: habra aliasing.');
end

% Demostracion de aliasing: tono de 260 Hz con fs = 500 Hz (> Nyquist)
f_alias_in  = 260;
f_alias_out = abs(f_alias_in - fs*round(f_alias_in/fs));  % = 240 Hz
fprintf('Aliasing: tono de %.0f Hz muestreado a %.0f Hz aparece en %.0f Hz\n', ...
        f_alias_in, fs, f_alias_out);

%% ------------------- 3. LINEA BASE DE RUIDO (Fase 1) -----------------
% En datos reales: capture con la antena desconectada/aula en reposo.
% En simulacion se usa ruido electromagnetico + banda ancha.
if ~usar_datos_reales
    base = ruido_em - mean(ruido_em);
    fprintf('Linea base: RMS = %.3f (unidades arbitrarias)\n', rms(base));
end

%% ------------------- 4. FFT Y VENTANAS (Etapa B) ---------------------
seg = x(1:N);                     % rafaga de N muestras
n   = (0:N-1).';

w_rect = ones(N,1);
w_hamm = hamming(N,'periodic');
w_bh   = blackmanharris(N,'periodic');

% FFT directa (definicion de TDF) normalizada por la ganancia coherente
fft_mag = @(w) abs(fft(seg.*w)) / sum(w);
f_ax    = (0:N-1).' * df;
half    = 1:N/2+1;

Xr = fft_mag(w_rect);  Xh = fft_mag(w_hamm);  Xb = fft_mag(w_bh);
dB = @(v) 20*log10(v + eps);

% --- Verificacion de la TDF con la definicion (sumatoria) ------------
% X[k] = sum_{n=0}^{N-1} x[n] e^{-j 2 pi k n / N}  (solo unos k, costoso)
k_test = round(60/df);
X_def  = sum(seg .* exp(-1j*2*pi*k_test*n/N));
X_fft  = fft(seg); X_fft = X_fft(k_test+1);
fprintf('Chequeo TDF en k=%d: |def - fft| = %.2e\n', k_test, abs(X_def-X_fft));

% --- Nivel de lobulos secundarios de cada ventana (respuesta de la
%     ventana, no de la senal): FFT con zero-padding ------------------
Nz = 2^16;
Wr = abs(fft(w_rect,Nz)); Wh = abs(fft(w_hamm,Nz)); Wb = abs(fft(w_bh,Nz));
pico_lobulo = @(W) lobulo_secundario_dB(W);
SLL_r = pico_lobulo(Wr);  SLL_h = pico_lobulo(Wh);  SLL_b = pico_lobulo(Wb);
fprintf('--- LOBULOS SECUNDARIOS (nivel pico relativo al principal) ---\n');
fprintf('Rectangular    : %6.1f dB\n', SLL_r);
fprintf('Hamming        : %6.1f dB  (mejora %.1f dB vs rect.)\n', SLL_h, SLL_r-SLL_h);
fprintf('Blackman-Harris: %6.1f dB  (mejora %.1f dB vs rect.)\n', SLL_b, SLL_r-SLL_b);

%% ------------------- 5. PSD POR WELCH (Etapa C) ----------------------
Lw   = N;                         % longitud de segmento
nov  = round(solap*Lw);           % 50 % de solapamiento
w_sel = blackmanharris(Lw,'periodic');   % ventana elegida (justificada en informe)
[Pxx, f_w] = pwelch(x, w_sel, nov, N, fs);          % [unidades^2/Hz]

% Deteccion del pico sismico dominante en la banda util
idx_b = f_w >= banda(1) & f_w <= banda(2);
[Pmax, im] = max(Pxx .* idx_b);
f_central  = f_w(im);
fprintf('--- PSD (Welch, 50%% solape, %d segmentos aprox.) ---\n', ...
        floor((L-nov)/(Lw-nov)));
fprintf('Frecuencia central detectada (pico dominante) = %.2f Hz\n', f_central);

% Picos principales (informativo)
[pk, loc] = findpeaks(10*log10(Pxx), f_w, 'MinPeakProminence', 15);
fprintf('Picos de la PSD [Hz]: %s\n', mat2str(round(loc.',1)));

%% ------------------- 6. FILTRO PASA-BANDA FIR ------------------------
% Diseno por ventanas (Hamming), fase lineal => retardo = orden/2 muestras
Wn  = banda/(fs/2);
b   = fir1(orden, Wn, 'bandpass', hamming(orden+1));
[H, f_h] = freqz(b, 1, 8192, fs);
atenuacion_60 = 20*log10(abs(H(find(f_h>=60,1))));
fprintf('--- FILTRO FIR ---\n');
fprintf('Orden = %d | banda = [%g %g] Hz | atenuacion a 60 Hz = %.1f dB\n', ...
        orden, banda(1), banda(2), atenuacion_60);

y = filtfilt(b, 1, x);            % fase cero (sin distorsion de fase)

%% ------------------- 7. GANANCIA DE SNR ------------------------------
% Pseñal y Pruido se estiman integrando la PSD:
%   senal : potencia dentro de la banda util
%   ruido : potencia fuera de la banda util
[Pyy, ~] = pwelch(y, w_sel, nov, N, fs);
bw = @(P,m) trapz(f_w(m), P(m));  % integral de la PSD en la mascara m
en_banda  = f_w >= banda(1) & f_w <= banda(2);
fuera     = ~en_banda;

Ps_in  = bw(Pxx, en_banda);   Pn_in  = bw(Pxx, fuera);
Ps_out = bw(Pyy, en_banda);   Pn_out = bw(Pyy, fuera);

SNR_in  = 10*log10(Ps_in  / Pn_in);
SNR_out = 10*log10(Ps_out / Pn_out);
gananciaSNR = SNR_out - SNR_in;
fprintf('--- SNR ---\n');
fprintf('SNR entrada = %.2f dB | SNR salida = %.2f dB | GANANCIA = %.2f dB\n', ...
        SNR_in, SNR_out, gananciaSNR);

if ~usar_datos_reales
    % Validacion con la referencia limpia (solo simulacion)
    err = y - x_ref_sis;
    SNR_ref_in  = 10*log10(var(x_ref_sis)/var(x - x_ref_sis));
    SNR_ref_out = 10*log10(var(x_ref_sis)/var(err));
    fprintf('[Simulacion] SNR vs referencia: %.2f dB -> %.2f dB (mejora %.2f dB)\n', ...
            SNR_ref_in, SNR_ref_out, SNR_ref_out - SNR_ref_in);
end

%% ------------------- 8. FIGURAS --------------------------------------
estilo = @() set(gca,'FontSize',9,'Box','on'); %#ok<NASGU>

% Fig 1: dominio del tiempo (cruda vs filtrada)
figure('Position',[100 100 700 380]);
tt = t <= 2;
subplot(2,1,1); plot(t(tt), x(tt),'k'); grid on;
ylabel('Amplitud'); title('Senal adquirida (sin filtrar)');
subplot(2,1,2); plot(t(tt), y(tt),'b'); grid on;
xlabel('Tiempo [s]'); ylabel('Amplitud'); title('Senal filtrada (FIR pasa-banda)');
exportgraphics(gcf, fullfile(outdir,'fig1_tiempo.png'),'Resolution',300);

% Fig 2: FFT sin filtrar, rectangular vs Hamming vs Blackman-Harris
figure('Position',[100 100 700 380]);
plot(f_ax(half), dB(Xr(half)),'Color',[.6 .6 .6]); hold on;
plot(f_ax(half), dB(Xh(half)),'r');
plot(f_ax(half), dB(Xb(half)),'b'); grid on;
xlabel('Frecuencia [Hz]'); ylabel('Magnitud [dB]');
legend('Rectangular','Hamming','Blackman-Harris','Location','northeast');
title(sprintf('FFT (N = %d, \\Deltaf = %.3f Hz)', N, df)); xlim([0 fs/2]);
exportgraphics(gcf, fullfile(outdir,'fig2_fft_ventanas.png'),'Resolution',300);

% Fig 3: respuesta de las ventanas (lobulos secundarios)
figure('Position',[100 100 700 380]);
fw = (0:Nz/2).' * (N/Nz);                  % en bins de la FFT
plot(fw, dB(Wr(1:Nz/2+1)/max(Wr)),'Color',[.6 .6 .6]); hold on;
plot(fw, dB(Wh(1:Nz/2+1)/max(Wh)),'r');
plot(fw, dB(Wb(1:Nz/2+1)/max(Wb)),'b'); grid on;
xlim([0 20]); ylim([-140 5]);
xlabel('Frecuencia [bins]'); ylabel('Respuesta [dB]');
legend('Rectangular','Hamming','Blackman-Harris');
title('Respuesta en frecuencia de las ventanas');
exportgraphics(gcf, fullfile(outdir,'fig3_ventanas.png'),'Resolution',300);

% Fig 4: PSD de Welch antes y despues
figure('Position',[100 100 700 380]);
plot(f_w, 10*log10(Pxx),'k'); hold on;
plot(f_w, 10*log10(Pyy + eps),'b'); grid on;
xline(banda(1),'--r'); xline(banda(2),'--r');
xlabel('Frecuencia [Hz]'); ylabel('PSD [dB/Hz]');
legend('Sin filtrar','Filtrada','Banda util','Location','northeast');
title('PSD por el metodo de Welch (50 % de solapamiento)');
exportgraphics(gcf, fullfile(outdir,'fig4_psd.png'),'Resolution',300);

% Fig 5: respuesta del filtro FIR
figure('Position',[100 100 700 380]);
subplot(2,1,1); plot(f_h, 20*log10(abs(H)+eps),'b'); grid on;
ylabel('Magnitud [dB]'); ylim([-120 5]); title('Respuesta del FIR pasa-banda');
subplot(2,1,2); plot(f_h, unwrap(angle(H)),'b'); grid on;
xlabel('Frecuencia [Hz]'); ylabel('Fase [rad]');
exportgraphics(gcf, fullfile(outdir,'fig5_filtro.png'),'Resolution',300);

%% ------------------- 9. RESUMEN PARA EL CORREO -----------------------
fprintf('\n=========== RESUMEN EJECUTIVO ===========\n');
fprintf('fs = %.0f Hz | N = %d | df = %.4f Hz\n', fs, N, df);
fprintf('Frecuencia central detectada = %.2f Hz\n', f_central);
fprintf('Ventana PSD: Blackman-Harris (lobulos %.1f dB vs rect. %.1f dB)\n', SLL_b, SLL_r);
fprintf('Mejora de SNR = %.2f dB\n', gananciaSNR);

%% ------------------- FUNCION LOCAL -----------------------------------
function sll = lobulo_secundario_dB(W)
% Nivel (dB) del mayor lobulo secundario relativo al lobulo principal.
% Recorre la magnitud hasta el primer minimo (fin del lobulo principal)
% y toma el maximo del resto del espectro de la ventana.
    W = W(1:floor(numel(W)/2)+1);
    W = W / max(W);
    k = 2;
    while k < numel(W) && W(k+1) < W(k)   % descenso del lobulo principal
        k = k + 1;
    end
    sll = 20*log10(max(W(k:end)));
end
