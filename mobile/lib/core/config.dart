/// App-wide constants. Change the repository constants if you fork the project.
class AppConfig {
  static const String appName = 'Crypto Opportunity Hunter AI';
  static const String appVersion = '1.0.0';
  static const String githubOwner = 'SUB1200';
  static const String githubRepo = 'crypto-opportunity-hunter';

  /// Raw GitHub URL that serves the JSON artifacts published by GitHub Actions.
  static const String defaultArtifactsBase =
      'https://raw.githubusercontent.com/$githubOwner/$githubRepo/main/docs/data';

  /// Default backend address (Android emulator talks to the host machine via 10.0.2.2).
  static const String defaultApiBase = 'http://10.0.2.2:8000';

  static const String repoUrl = 'https://github.com/$githubOwner/$githubRepo';

  static const int defaultRefreshSeconds = 60;
  static const List<String> timeframes = ['5m', '15m', '30m', '1h', '2h', '4h'];
}
