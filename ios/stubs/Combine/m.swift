public protocol ObservableObject: AnyObject {}
@propertyWrapper public struct Published<T> { public var wrappedValue: T; public init(wrappedValue: T) { self.wrappedValue = wrappedValue } }
